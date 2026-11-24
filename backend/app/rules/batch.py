"""7일치 항적 전체에 탐지 규칙을 돌려 실측 건수를 기록한다.

실행(저장소 루트): python -m backend.app.rules.batch [--no-db]
산출: data/processed/events_noaa.parquet, docs/results/img/phase4_examples.png,
      metrics.json[phase4_rules], RESULTS.md, PostGIS events 테이블
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import DETECTORS, EVENT_NAMES, Context
from ..config import load_thresholds
from .common import to_frame

ROOT = Path(__file__).resolve().parents[3]
DSN = os.getenv("SEALENS_PG_DSN", "postgresql://sealens:sealens@localhost:5432/sealens")


def run(tracks: pd.DataFrame, ctx: Context) -> tuple[pd.DataFrame, dict]:
    th = load_thresholds()
    events, timing = [], {}
    for name, (fn, key) in DETECTORS.items():
        t = time.time()
        found = fn(tracks, ctx, th[key])
        timing[name] = round(time.time() - t, 1)
        print(f"{EVENT_NAMES[name]}: {len(found)}건 ({timing[name]}초)")
        events.extend(found)
    return to_frame(events), timing


def summarize(ev: pd.DataFrame, tracks: pd.DataFrame, timing: dict) -> dict:
    days = tracks["ts"].dt.normalize().nunique()
    vessel_days = int(tracks.assign(d=tracks["ts"].dt.normalize()).drop_duplicates(["masked_id", "d"]).shape[0])
    out = {"days": int(days), "vessels": int(tracks["masked_id"].nunique()), "vessel_days": vessel_days,
           "events_total": int(len(ev)), "per_type": {}, "timing_sec": timing}
    for t in DETECTORS:
        e = ev[ev["type"] == t]
        vessels = {v for vs in e["vessels"] for v in vs}
        out["per_type"][t] = {
            "events": int(len(e)), "vessels": len(vessels),
            "per_1000_vessel_days": round(len(e) / vessel_days * 1000, 2) if vessel_days else None,
            "score_median": float(e["score"].median()) if len(e) else None,
            "score_ge_70": int((e["score"] >= 70).sum()),
            "duration_min_median": float(e["duration_min"].median()) if len(e) else None,
        }
    return out


def plot_examples(ev: pd.DataFrame, tracks: pd.DataFrame, path: Path) -> list[dict]:
    """유형별 최고 점수 사례의 항적을 그린다 (선박명은 가상 ID)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    colors = {"dark": "#ff5a5f", "rendezvous": "#ffb020", "deviation": "#ffd23f", "loitering": "#ff9f43",
              "static_mismatch": "#4f8cff"}
    fig, axes = plt.subplots(1, 5, figsize=(22, 5), facecolor="#0b1424")
    picked = []
    for ax, t in zip(axes, DETECTORS):
        ax.set_facecolor("#0b1424")
        ax.tick_params(colors="#8a9bb8", labelsize=7)
        e = ev[ev["type"] == t].sort_values("score", ascending=False)
        if e.empty:
            ax.set_title(f"{EVENT_NAMES[t]}: 사례 없음", color="#e6edf7")
            continue
        r = e.iloc[0]
        pad = pd.Timedelta(hours=2)
        for i, vid in enumerate(r["vessels"]):
            v = tracks[(tracks["masked_id"] == vid) & tracks["ts"].between(r["start_ts"] - pad, r["end_ts"] + pad)]
            ax.plot(v["lon"], v["lat"], "-", color="#e6edf7" if i == 0 else "#c77dff", lw=1, alpha=0.8, label=vid)
            inside = v[v["ts"].between(r["start_ts"], r["end_ts"])]
            ax.plot(inside["lon"], inside["lat"], ".", color=colors[t], ms=3)
        if t == "dark":
            d = r["details"]
            ax.plot([r["lon"], d["reappear_lon"]], [r["lat"], d["reappear_lat"]], ":", color="#ff5a5f")
            ax.plot(d["pred_lon"], d["pred_lat"], "o", mfc="none", color="#4f8cff", label="예측 위치")
        ax.set_title(f"{EVENT_NAMES[t]} · 점수 {r['score']}\n" + " · ".join(r["reasons"][:2]), color="#e6edf7", fontsize=9)
        ax.legend(fontsize=7, facecolor="#111d33", labelcolor="#e6edf7", edgecolor="#2a3a58")
        ax.set_aspect(1 / np.cos(np.radians(r["lat"])))
        picked.append({"type": t, "vessels": r["vessels"], "score": int(r["score"]), "reasons": r["reasons"]})
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110, facecolor=fig.get_facecolor())
    plt.close(fig)
    return picked


def load_db(ev: pd.DataFrame, source: str = "noaa") -> int:
    import psycopg
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "db" / "init" / "03_events.sql").read_text(encoding="utf-8"))
        cur.execute("DELETE FROM alerts WHERE event_id IN (SELECT id FROM events WHERE source = %s)", (source,))
        cur.execute("DELETE FROM events WHERE source = %s", (source,))
        with cur.copy("COPY events (type, masked_ids, vessel_ids, start_ts, end_ts, geom, score, reasons, details, source) "
                      "FROM STDIN") as cp:
            for r in ev.itertuples():
                cp.write_row((r.type, list(r.vessels), [], r.start_ts, r.end_ts,
                              f"SRID=4326;POINT({r.lon} {r.lat})", int(r.score), list(r.reasons),
                              json.dumps(r.details, ensure_ascii=False, default=str), source))
        cur.execute("SELECT count(*) FROM events WHERE source = %s", (source,))
        return cur.fetchone()[0]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from ml.report import update_metrics, update_results_section

    t0 = time.time()
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    ctx = Context.load_default(ROOT)
    ev, timing = run(tracks, ctx)
    ev.to_parquet(ROOT / "data" / "processed" / "events_noaa.parquet", index=False)
    stats = summarize(ev, tracks, timing)
    stats["examples"] = plot_examples(ev, tracks, ROOT / "docs" / "results" / "img" / "phase4_examples.png")
    stats["elapsed_sec"] = round(time.time() - t0, 1)
    if not args.no_db:
        stats["db_events_loaded"] = load_db(ev)
    update_metrics("phase4_rules", stats)

    rows = "\n".join(
        f"| {EVENT_NAMES[t]} | {p['events']:,} | {p['vessels']:,} | {p['per_1000_vessel_days']} | "
        f"{p['score_median'] if p['score_median'] is not None else '-'} | {p['score_ge_70']:,} | "
        f"{p['duration_min_median'] if p['duration_min_median'] is not None else '-'} | {timing[t]} |"
        for t, p in stats["per_type"].items())
    examples = "\n".join(f"- {EVENT_NAMES[x['type']]} ({', '.join(x['vessels'])}, 점수 {x['score']}): "
                         f"{' · '.join(x['reasons'])}" for x in stats["examples"])
    md = f"""
## Phase 4 · 이상행위 탐지 규칙 5종 (라벨 없는 실측 건수)
측정: `python -m backend.app.rules.batch` · NOAA {stats['days']}일, 선박 {stats['vessels']:,}척, 선박·일 {stats['vessel_days']:,} · 처리 {stats['elapsed_sec']}초

| 유형 | 이벤트 수 | 관련 선박 수 | 1,000 선박·일당 | 규칙 점수 중앙값 | 70점 이상 | 지속 시간 중앙값(분) | 처리 시간(초) |
|---|---|---|---|---|---|---|---|
{rows}

- 실제 이상 라벨이 없으므로 정확도가 아니라 **발생 건수**다. 정밀도·재현율은 Phase 5 합성 이상 주입으로 측정한다.
- 임계값: `backend/app/config/thresholds.yaml` · 사례 이미지: `docs/results/img/phase4_examples.png`

유형별 최고 점수 사례
{examples}
"""
    update_results_section("phase4_rules", md)
    print(f"완료: 이벤트 {len(ev):,}건, {stats['elapsed_sec']}초")


if __name__ == "__main__":
    main()
