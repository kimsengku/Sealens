"""7일치 이벤트 → 위험도·SHAP·요약 → PostGIS alerts.

실행(저장소 루트, GPU 있으면 사용): python -m backend.app.scoring.batch [--no-db]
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

ROOT = Path(__file__).resolve().parents[3]
DSN = os.getenv("SEALENS_PG_DSN", "postgresql://sealens:sealens@localhost:5432/sealens")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()

    import torch

    from ml.report import update_metrics, update_results_section
    from ..rules import Context, EVENT_NAMES, detect_all
    from .labels import LEVEL_NAMES
    from .scorer import RiskScorer

    t0 = time.time()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    vessels = pd.read_parquet(ROOT / "data" / "processed" / "noaa_vessels.parquet").drop(columns=["mmsi"])
    ctx = Context.load_default(ROOT)
    print(f"예측기: {'LSTM' if ctx.predictor else '등속'} · 장치 {device}")

    t = time.time()
    events = detect_all(tracks, ctx)
    events.to_parquet(ROOT / "data" / "processed" / "events_noaa.parquet", index=False)
    print(f"이벤트 {len(events)}건 재탐지 · {time.time() - t:.0f}초")

    tracks_by_vessel = {v: g.sort_values("ts") for v, g in tracks.groupby("masked_id")}
    ex = events.explode("vessels")
    events_by_vessel = {v: g for v, g in ex.groupby("vessels")}
    scorer = RiskScorer(ROOT, ctx, device)

    t = time.time()
    alerts = []
    for i, ev in enumerate(events.to_dict("records")):
        alerts.append(scorer.build_alert(ev, tracks, tracks_by_vessel, events_by_vessel, vessels, events))
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{len(events)}")
    score_sec = time.time() - t
    events = events.assign(risk=[a["risk"] for a in alerts], level=[a["level"] for a in alerts],
                           alert=[a["alert"] for a in alerts], method=[a["method"] for a in alerts])
    print(f"위험도 산출 {len(alerts)}건 · {score_sec:.0f}초 ({score_sec / max(1, len(alerts)) * 1000:.0f}ms/건)")

    stats = summarize_stats(events, alerts, score_sec)
    if not args.no_db:
        stats["db"] = load_db(events, alerts, tracks, stats)
    stats["elapsed_sec"] = round(time.time() - t0, 1)
    update_metrics("phase6_risk", stats)
    write_results(stats, EVENT_NAMES, LEVEL_NAMES)
    print(f"완료 · {stats['elapsed_sec']}초")


def summarize_stats(events: pd.DataFrame, alerts: list[dict], score_sec: float) -> dict:
    per_type = {}
    for t, g in events.groupby("type"):
        per_type[t] = {"events": int(len(g)), "risk_median": float(g["risk"].median()),
                       "alerts": int(g["alert"].sum()),
                       "levels": {k: int(v) for k, v in g["level"].value_counts().items()},
                       "rule_score_median": float(g["score"].median())}
    dark = events[events["type"] == "dark"]
    dd = pd.json_normalize(dark["details"].tolist()) if len(dark) else pd.DataFrame()
    dark_pred = {}
    if len(dd):
        both = dd.dropna(subset=["pred_error_lstm_nm"])
        dark_pred = {"lstm_available": int(len(both)),
                     "lstm_error_median_nm": float(both["pred_error_lstm_nm"].median()),
                     "dr_error_median_nm": float(both["pred_error_dr_nm"].median()),
                     "dr_closer_ratio": round(float((both["pred_error_dr_nm"] < both["pred_error_lstm_nm"]).mean()), 4),
                     "used": str(dd["pred_method"].mode().iloc[0])}
    top = sorted(zip(events.to_dict("records"), alerts), key=lambda x: -x[1]["risk"])
    examples, seen = [], set()
    for ev, a in top:
        if ev["type"] in seen:
            continue
        seen.add(ev["type"])
        examples.append({"type": ev["type"], "vessels": ev["vessels"], "risk": a["risk"], "level": a["level"],
                         "summary": a["summary"], "shap": [(s["label"], s["value_text"], s["contribution"]) for s in a["shap"][:5]]})
    corr = float(np.corrcoef(events["score"], events["risk"])[0, 1]) if len(events) > 2 else None
    return {"events": int(len(events)), "alerts": int(events["alert"].sum()),
            "levels": {k: int(v) for k, v in events["level"].value_counts().items()},
            "per_type": per_type, "dark_prediction": dark_pred, "rule_vs_risk_corr": round(corr, 4) if corr else None,
            "score_ms_per_event": round(score_sec / max(1, len(events)) * 1000, 1), "examples": examples}


def load_db(events: pd.DataFrame, alerts: list[dict], tracks: pd.DataFrame, stats: dict) -> dict:
    import psycopg

    def js(x):
        return json.dumps(x, ensure_ascii=False, default=lambda o: o.isoformat() if hasattr(o, "isoformat") else
                          (o.tolist() if hasattr(o, "tolist") else str(o)))

    metrics = json.loads((ROOT / "docs" / "results" / "metrics.json").read_text(encoding="utf-8"))
    p5 = metrics.get("phase5_evaluation", {}).get("detection", {}).get("hybrid_gbm(supervised)", {})
    last_day = tracks["ts"].dt.normalize().max()
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        for f in ("03_events.sql", "04_alerts.sql"):
            cur.execute((ROOT / "db" / "init" / f).read_text(encoding="utf-8"))
        cur.execute("DELETE FROM alerts WHERE event_id IN (SELECT id FROM events WHERE source = 'noaa')")
        cur.execute("DELETE FROM events WHERE source = 'noaa'")
        n = 0
        for ev, a in zip(events.to_dict("records"), alerts):
            cur.execute(
                """INSERT INTO events (type, masked_ids, vessel_ids, start_ts, end_ts, geom, score, reasons, details, source)
                   VALUES (%s, %s, %s, %s, %s, ST_GeogFromText(%s), %s, %s, %s, 'noaa') RETURNING id""",
                (ev["type"], list(ev["vessels"]), [], ev["start_ts"], ev["end_ts"], f"SRID=4326;POINT({ev['lon']} {ev['lat']})",
                 int(ev["score"]), list(ev["reasons"]), js(ev["details"])))
            eid = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO alerts (event_id, risk, level, alert, probability, method, shap, summary, details, source, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'noaa', %s)""",
                (eid, a["risk"], a["level"], a["alert"], a["probability"], a["method"], js(a["shap"]), a["summary"],
                 js(a["details"]), ev["end_ts"] + pd.Timedelta(minutes=1)))
            n += 1
        kpi = {
            "monitored_vessels": {"value": int(tracks.loc[tracks["ts"].dt.normalize() == last_day, "masked_id"].nunique()),
                                  "date": str(last_day.date())},
            "model": {"f1": p5.get("f1"), "precision": p5.get("precision"), "recall": p5.get("recall"),
                      "target": 0.85, "method": "hybrid_gbm(supervised)"},
            "data_range": {"start": str(tracks["ts"].min()), "end": str(tracks["ts"].max()), "source": "NOAA"},
        }
        for k, v in kpi.items():
            cur.execute("INSERT INTO kpi (key, value, updated_at) VALUES (%s, %s, now()) "
                        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()", (k, js(v)))
    return {"alerts_loaded": n, "kpi_keys": list(kpi)}


def write_results(s: dict, names: dict, level_names: dict) -> None:
    from ml.report import update_results_section
    rows = "\n".join(
        f"| {names[t]} | {p['events']} | {p['rule_score_median']:.0f} | {p['risk_median']:.0f} | {p['alerts']} | "
        f"{p['levels'].get('very_high', 0)} / {p['levels'].get('high', 0)} / {p['levels'].get('caution', 0)} / {p['levels'].get('low', 0)} |"
        for t, p in s["per_type"].items())
    dp = s["dark_prediction"]
    ex = "\n".join(f"- **{names[e['type']]} {', '.join(e['vessels'])} · 위험도 {e['risk']}({level_names[e['level']]})**: {e['summary']}  \n"
                   f"  SHAP 상위: " + ", ".join(f"{l} {v} (+{c:.2f})" for l, v, c in e["shap"]) for e in s["examples"])
    md = f"""
## Phase 6 · 위험도·SHAP·자동 요약
측정: `python -m backend.app.scoring.batch` · 이벤트 {s['events']}건 · 경보(결합 모델 임계값 이상) {s['alerts']}건 · 이벤트당 {s['score_ms_per_event']}ms · 처리 {s.get('elapsed_sec', '-')}초

| 유형 | 이벤트 | 규칙 점수 중앙값 | 위험도 중앙값 | 경보 | 매우 높음 / 높음 / 주의 / 낮음 |
|---|---|---|---|---|---|
{rows}

- 위험도 = 결합 모델(Phase 5) 이상 확률 × 100. 정적정보 불일치는 규칙 점수 사용
- 규칙 점수와 위험도의 상관계수 {s['rule_vs_risk_corr']} → 규칙만으로 높던 이벤트 일부를 AI가 낮춤 (Phase 4 항로 이탈 과다 경보 보완)
- 신호 소실 재수신 위치 예측 비교 ({dp.get('lstm_available', 0)}건): 차이 중앙값 LSTM {dp.get('lstm_error_median_nm', 0):.2f}NM / 등속 {dp.get('dr_error_median_nm', 0):.2f}NM, 등속이 더 가까운 비율 {dp.get('dr_closer_ratio', 0):.0%} → 판정에는 {dp.get('used')} 사용, LSTM 예측은 상세 화면에 함께 표시

유형별 최고 위험도 사례 (자동 요약 원문)
{ex}
"""
    update_results_section("phase6_risk", md)


if __name__ == "__main__":
    main()
