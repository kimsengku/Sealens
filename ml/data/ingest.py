"""NOAA AIS 원본(zip CSV) → 해역 자르기 → 정제 → 항해 분할 → 마스킹 → Parquet.

실행: python -m ml.data.ingest
산출: data/processed/noaa_tracks.parquet, data/processed/noaa_vessels.parquet(원본 MMSI 포함, git 제외)
      data/sample/noaa_sample.parquet, docs/results/metrics.json[phase2_noaa], RESULTS.md
"""
from __future__ import annotations

import argparse
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import yaml

from ml.data import clean
from ml.report import update_metrics, update_results_section

ROOT = Path(__file__).resolve().parents[2]
CONFIG = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))

DTYPES = {"MMSI": "int64", "VesselName": "string", "IMO": "string", "CallSign": "string",
          "Cargo": "float32", "TransceiverClass": "string"}


def read_region(zip_path: Path, bbox: dict, chunksize: int = 1_000_000) -> tuple[pd.DataFrame, int]:
    total, parts = 0, []
    with zipfile.ZipFile(zip_path) as z:
        name = z.namelist()[0]
        with z.open(name) as f:
            for chunk in pd.read_csv(f, chunksize=chunksize, dtype=DTYPES):
                total += len(chunk)
                m = (chunk["LAT"].between(bbox["lat_min"], bbox["lat_max"])
                     & chunk["LON"].between(bbox["lon_min"], bbox["lon_max"]))
                parts.append(chunk[m])
    return pd.concat(parts, ignore_index=True), total


def missing_rates(df: pd.DataFrame) -> dict:
    return {c: round(float(df[c].isna().mean()), 4) for c in df.columns if df[c].isna().any()}


def pick_sample(tracks: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """선종 그룹별로 움직이는 선박 몇 척의 첫날 항적만 뽑는다."""
    moving = tracks.groupby("masked_id")["sog"].median()
    moving = moving[moving >= cfg["moving_median_sog"]].index
    cand = tracks[tracks["masked_id"].isin(moving)]
    chosen = (cand[["masked_id", "type_group"]].drop_duplicates()
              .sort_values("masked_id").groupby("type_group").head(cfg["per_group"])["masked_id"])
    first_day = tracks["ts"].dt.normalize().min()
    s = tracks[tracks["masked_id"].isin(chosen) & (tracks["ts"].dt.normalize() == first_day)]
    return s.reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT / "data" / "raw" / "noaa"))
    ap.add_argument("--out", default=str(ROOT / "data" / "processed"))
    ap.add_argument("--sample", default=str(ROOT / "data" / "sample"))
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔(cp949)에서 한글 깨짐 방지

    t0 = time.time()
    bbox = CONFIG["noaa"]["bbox"]
    zips = sorted(Path(args.src).glob("AIS_*.zip"))
    if not zips:
        raise SystemExit(f"원본 파일이 없습니다: {args.src}")

    stats: dict = {"source_files": [z.name for z in zips], "region": CONFIG["noaa"]["region_name"], "bbox": bbox}
    raw_parts, rows_total = [], 0
    for z in zips:
        part, n = read_region(z, bbox)
        print(f"{z.name}: 전체 {n:,}행 → 해역 {len(part):,}행")
        stats.setdefault("rows_per_file", {})[z.name] = {"total": n, "in_region": len(part)}
        rows_total += n
        raw_parts.append(part)
    raw = pd.concat(raw_parts, ignore_index=True)
    stats["rows_total"] = rows_total
    stats["rows_in_region"] = len(raw)
    stats["vessels_in_region_raw"] = int(raw["MMSI"].nunique())

    df = clean.normalize(raw)
    stats["missing_rate_after_normalize"] = missing_rates(df)
    df, s = clean.drop_invalid(df, CONFIG["cleaning"])
    stats.update(s)
    df, s = clean.remove_spikes(df, CONFIG["cleaning"]["max_implied_speed_kn"])
    stats.update(s)
    df, s = clean.split_trips(df, CONFIG["trips"]["gap_hours"], CONFIG["trips"]["min_points"])
    stats.update(s)

    vessels = clean.build_vessel_table(df, CONFIG["masking"]["salt"])
    tracks = clean.apply_masking(df, vessels)

    interval = tracks.groupby("trip_id")["ts"].diff().dt.total_seconds().dropna()
    stats.update({
        "rows_final": len(tracks),
        "vessels_final": int(tracks["masked_id"].nunique()),
        "time_start": str(tracks["ts"].min()),
        "time_end": str(tracks["ts"].max()),
        "report_interval_sec": {"median": float(interval.median()), "p90": float(interval.quantile(0.9))},
        "vessels_by_type_group": {k: int(v) for k, v in vessels["type_group"].value_counts().items()},
    })

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tracks.to_parquet(out / "noaa_tracks.parquet", index=False)
    vessels.to_parquet(out / "noaa_vessels.parquet", index=False)

    sample = pick_sample(tracks, CONFIG["sample"])
    sp = Path(args.sample)
    sp.mkdir(parents=True, exist_ok=True)
    sample.to_parquet(sp / "noaa_sample.parquet", index=False)
    stats["sample"] = {"rows": len(sample), "vessels": int(sample["masked_id"].nunique()),
                       "bytes": (sp / "noaa_sample.parquet").stat().st_size}
    stats["elapsed_sec"] = round(time.time() - t0, 1)

    update_metrics("phase2_noaa", stats)
    write_results(stats)
    print(f"완료: {len(tracks):,}행, 선박 {stats['vessels_final']:,}척, 항해 {stats['trips']:,}개, {stats['elapsed_sec']}초")


def write_results(s: dict) -> None:
    removed = ["removed_invalid_mmsi", "removed_invalid_position", "removed_sog_over_max",
               "removed_duplicates", "removed_position_spikes", "removed_short_trip_points"]
    rows = "\n".join(f"| {k} | {s[k]:,} |" for k in removed)
    types = "\n".join(f"| {k} | {v:,} |" for k, v in s["vessels_by_type_group"].items())
    miss = ", ".join(f"{k} {v:.1%}" for k, v in s["missing_rate_after_normalize"].items())
    md = f"""
## Phase 2 · NOAA AIS 데이터 파이프라인
측정: `python -m ml.data.ingest` · 원본: {', '.join(s['source_files'])} · 해역: {s['region']}

| 항목 | 값 |
|---|---|
| 원본 전체 행 수 | {s['rows_total']:,} |
| 해역 내 행 수 | {s['rows_in_region']:,} |
| 해역 내 선박 수(정제 전) | {s['vessels_in_region_raw']:,} |
| 최종 행 수 | {s['rows_final']:,} |
| 최종 선박 수 | {s['vessels_final']:,} |
| 항해(trip) 수 | {s['trips']:,} |
| 기간(UTC) | {s['time_start']} ~ {s['time_end']} |
| 보고 간격 중앙값 / 90% | {s['report_interval_sec']['median']:.0f}초 / {s['report_interval_sec']['p90']:.0f}초 |
| 처리 시간 | {s['elapsed_sec']}초 |

제거 내역

| 규칙 | 제거 행 수 |
|---|---|
{rows}

선종 그룹별 선박 수

| 그룹 | 선박 수 |
|---|---|
{types}

결측률(정규화 후): {miss}

샘플 `data/sample/noaa_sample.parquet`: {s['sample']['rows']:,}행, 선박 {s['sample']['vessels']}척, {s['sample']['bytes'] / 1024:.0f}KB
"""
    update_results_section("phase2_noaa", md)


if __name__ == "__main__":
    main()
