"""해역 격자별 AIS 수신 품질 지도(커버리지 맵).

신호 소실이 '수신 음영(자연 소실)'인지 '수신 양호 해역에서의 소실(의도적 의심)'인지 구분하는 데 쓴다.
각 보고에서 같은 항해의 다음 보고까지 걸린 시간을, 출발 점이 속한 칸에 집계한다.

실행: python -m ml.coverage
산출: ml/artifacts/coverage_noaa.geojson, docs/results/img/phase3_coverage.png,
      metrics.json[phase3_coverage], RESULTS.md
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
ARTIFACTS = ROOT / "ml" / "artifacts"

GOOD, POOR, UNKNOWN = "good", "poor", "unknown"


def cell_index(lat, lon, bbox: dict, cell_deg: float):
    i = np.floor((np.asarray(lat) - bbox["lat_min"]) / cell_deg).astype(int)
    j = np.floor((np.asarray(lon) - bbox["lon_min"]) / cell_deg).astype(int)
    return i, j


def build_coverage(tracks: pd.DataFrame, bbox: dict, cfg: dict) -> pd.DataFrame:
    df = tracks.sort_values(["trip_id", "ts"])
    nxt = df.groupby("trip_id")["ts"].shift(-1)
    interval = (nxt - df["ts"]).dt.total_seconds()
    df = df.assign(interval=interval).dropna(subset=["interval"])
    i, j = cell_index(df["lat"], df["lon"], bbox, cfg["cell_deg"])
    df = df.assign(ci=i, cj=j, is_gap=df["interval"] > cfg["gap_sec"])
    cells = df.groupby(["ci", "cj"]).agg(
        n_msgs=("interval", "size"),
        n_vessels=("masked_id", "nunique"),
        median_interval_sec=("interval", "median"),
        gap_rate=("is_gap", "mean"),
    ).reset_index()
    cells["status"] = classify(cells, cfg)
    cells["lat_min"] = bbox["lat_min"] + cells["ci"] * cfg["cell_deg"]
    cells["lon_min"] = bbox["lon_min"] + cells["cj"] * cfg["cell_deg"]
    return cells


def classify(cells: pd.DataFrame, cfg: dict) -> np.ndarray:
    enough = (cells["n_msgs"] >= cfg["min_msgs"]) & (cells["n_vessels"] >= cfg["min_vessels"])
    good = (cells["gap_rate"] <= cfg["good_max_gap_rate"]) & \
        (cells["median_interval_sec"] <= cfg["good_max_median_interval_sec"])
    return np.where(~enough, UNKNOWN, np.where(good, GOOD, POOR))


class CoverageMap:
    """위치 → 수신 상태(good/poor/unknown) 조회 (Phase 4 신호 소실 판별에서 사용)."""

    def __init__(self, cells: pd.DataFrame, bbox: dict, cell_deg: float):
        self.bbox, self.cell_deg = bbox, cell_deg
        self._lookup = {(int(r.ci), int(r.cj)): r.status for r in cells.itertuples()}

    def status(self, lat, lon) -> np.ndarray:
        i, j = cell_index(np.atleast_1d(lat), np.atleast_1d(lon), self.bbox, self.cell_deg)
        return np.array([self._lookup.get((a, b), UNKNOWN) for a, b in zip(i, j)])

    @classmethod
    def load(cls, path: Path | None = None) -> "CoverageMap":
        gj = json.loads((path or ARTIFACTS / "coverage_noaa.geojson").read_text(encoding="utf-8"))
        cells = pd.DataFrame([f["properties"] for f in gj["features"]])
        return cls(cells, gj["bbox"], gj["cell_deg"])


def to_geojson(cells: pd.DataFrame, bbox: dict, d: float) -> dict:
    feats = []
    for r in cells.itertuples():
        a, b = r.lon_min, r.lat_min
        ring = [[a, b], [a + d, b], [a + d, b + d], [a, b + d], [a, b]]
        feats.append({"type": "Feature",
                      "geometry": {"type": "Polygon", "coordinates": [[[round(x, 5), round(y, 5)] for x, y in ring]]},
                      "properties": {"ci": int(r.ci), "cj": int(r.cj), "status": r.status, "n_msgs": int(r.n_msgs),
                                     "n_vessels": int(r.n_vessels), "median_interval_sec": float(r.median_interval_sec),
                                     "gap_rate": round(float(r.gap_rate), 4)}})
    return {"type": "FeatureCollection", "bbox": bbox, "cell_deg": d, "features": feats}


def plot(cells: pd.DataFrame, d: float, lat0: float, path: Path, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch, Rectangle
    plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]

    colors = {GOOD: "#3ddc84", POOR: "#ff5a5f", UNKNOWN: "#2a3a58"}
    names = {GOOD: "수신 양호", POOR: "수신 불량(음영 의심)", UNKNOWN: "판단 보류(통항 적음)"}
    fig, ax = plt.subplots(figsize=(12, 7.5), facecolor="#0b1424")
    ax.set_facecolor("#0b1424")
    for r in cells.itertuples():
        ax.add_patch(Rectangle((r.lon_min, r.lat_min), d, d, color=colors[r.status], alpha=0.85, lw=0))
    ax.autoscale_view()
    ax.legend(handles=[Patch(color=colors[k], label=f"{names[k]} ({(cells['status'] == k).sum()})") for k in colors],
              loc="lower left", facecolor="#111d33", labelcolor="#e6edf7", edgecolor="#2a3a58")
    ax.set_title(title, color="#e6edf7")
    ax.tick_params(colors="#8a9bb8")
    ax.set_aspect(1 / np.cos(np.radians(lat0)))
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from ml.report import update_metrics, update_results_section

    t0 = time.time()
    cfg, bbox = CONFIG["coverage"], CONFIG["noaa"]["bbox"]
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    cells = build_coverage(tracks, bbox, cfg)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "coverage_noaa.geojson").write_text(
        json.dumps(to_geojson(cells, bbox, cfg["cell_deg"]), ensure_ascii=False), encoding="utf-8")
    lat0 = (bbox["lat_min"] + bbox["lat_max"]) / 2
    plot(cells, cfg["cell_deg"], lat0, ROOT / "docs" / "results" / "img" / "phase3_coverage.png",
         f"AIS 수신 커버리지 맵 (격자 {cfg['cell_deg']}°, 공백 기준 {cfg['gap_sec'] // 60}분)")

    counts = {k: int(v) for k, v in cells["status"].value_counts().items()}
    msgs_by_status = {k: int(v) for k, v in cells.groupby("status")["n_msgs"].sum().items()}
    total_msgs = int(cells["n_msgs"].sum())
    gap_by_status = {k: round(float(g["gap_rate"].mul(g["n_msgs"]).sum() / g["n_msgs"].sum()), 4)
                     for k, g in cells.groupby("status")}
    stats = {"cells_with_data": int(len(cells)), "cells_by_status": counts, "msgs_by_status": msgs_by_status,
             "weighted_gap_rate_by_status": gap_by_status, "total_intervals": total_msgs,
             "elapsed_sec": round(time.time() - t0, 1)}
    update_metrics("phase3_coverage", stats)

    names = {"good": "수신 양호", "poor": "수신 불량", "unknown": "판단 보류"}
    rows = "\n".join(
        f"| {names[k]} | {counts.get(k, 0):,} | {msgs_by_status.get(k, 0):,} ({msgs_by_status.get(k, 0) / total_msgs:.1%}) "
        f"| {gap_by_status.get(k, 0):.1%} |" for k in ("good", "poor", "unknown"))
    md = f"""
## Phase 3 · 수신 커버리지 맵
측정: `python -m ml.coverage` · 격자 {cfg['cell_deg']}° · 공백 = 다음 보고까지 {cfg['gap_sec']}초 초과 · 처리 {stats['elapsed_sec']}초

| 상태 | 칸 수 | 보고 간격 수 (비율) | 공백 비율(가중) |
|---|---|---|---|
{rows}

- 판정: 메시지 {cfg['min_msgs']}개·선박 {cfg['min_vessels']}척 미만이면 판단 보류, 그 외 공백 비율 ≤ {cfg['good_max_gap_rate']:.0%} 이고 보고 간격 중앙값 ≤ {cfg['good_max_median_interval_sec']}초면 수신 양호
- 이미지: `docs/results/img/phase3_coverage.png`
"""
    update_results_section("phase3_coverage", md)
    print(f"완료: 칸 {len(cells):,}개 {counts}, {stats['elapsed_sec']}초")


if __name__ == "__main__":
    main()
