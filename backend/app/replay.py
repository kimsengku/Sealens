"""실시간 재생 벤치마크 (서버 없이 같은 엔진을 최대 속도로 돌려 처리량·탐지 시간 실측).

실행(저장소 루트): python -m backend.app.replay --speed 8 --hours 6
- 1초 틱마다 speed초 분량을 넣는 서버 루프를 기다림 없이 흉내 낸다
- 서버 실행은 docker compose 후 POST /replay/start (WebSocket /ws)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=None)
    ap.add_argument("--hours", type=float, default=6.0, help="재생할 시뮬레이션 시간")
    ap.add_argument("--device", default="cpu", help="서버(Docker)와 같은 조건이면 cpu")
    args = ap.parse_args()

    from ml.report import update_metrics, update_results_section
    from .config import load_thresholds
    from .live.engine import LiveEngine, Replay
    from .rules import Context
    from .scoring.scorer import RiskScorer

    cfg = load_thresholds()["live"]
    speed = args.speed or cfg["default_speed"]
    t = time.time()
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    vessels = pd.read_parquet(ROOT / "data" / "processed" / "noaa_vessels.parquet").drop(columns=["mmsi"])
    ctx = Context.load_default(ROOT)
    scorer = RiskScorer(ROOT, ctx, args.device)
    load_sec = time.time() - t
    start = pd.Timestamp(cfg["start_ts"])
    replay = Replay(tracks, start)
    engine = LiveEngine(ctx, scorer, vessels, cfg)
    engine.feed(replay.history(cfg["buffer_hours"]), start)
    engine.take_changes()
    engine.stats.messages = 0
    engine.stats.ingest_sec = 0.0
    print(f"준비 {load_sec:.1f}초 · 시작 {start} · ×{speed} · {args.hours}시간 재생")

    tick_real = float(cfg["tick_sec"])
    tick_work, alerts, ticks, per_tick_msgs = [], [], 0, []
    t_run = time.perf_counter()
    end = start + pd.Timedelta(hours=args.hours)
    while replay.clock < end:
        t0 = time.perf_counter()
        batch = replay.advance(tick_real * speed)
        engine.feed(batch, replay.clock)
        engine.take_changes()
        per_tick_msgs.append(len(batch))
        if engine.due(replay.clock):
            found = engine.detect(replay.clock)
            alerts.extend(found)
        tick_work.append(time.perf_counter() - t0)
        ticks += 1
    run_sec = time.perf_counter() - t_run
    st = engine.stats
    sim_sec = args.hours * 3600
    detect = np.array(st.detect_sec) if st.detect_sec else np.zeros(1)
    score = np.array(st.score_sec) if st.score_sec else np.zeros(1)
    tw = np.array(tick_work)
    stats = {
        "speed": speed, "sim_hours": args.hours, "device": args.device, "start_ts": str(start),
        "messages": st.messages, "ticks": ticks, "messages_per_tick_mean": round(float(np.mean(per_tick_msgs)), 1),
        "ingest_msgs_per_sec": round(st.messages / max(st.ingest_sec, 1e-9)),
        "required_msgs_per_sec_at_speed": round(st.messages / sim_sec * speed, 1),
        "detect_runs": st.detect_runs, "detect_sec_mean": round(float(detect.mean()), 3),
        "detect_sec_p95": round(float(np.quantile(detect, 0.95)), 3),
        "scored_events": len(st.score_sec), "score_ms_mean": round(float(score.mean() * 1000), 1),
        "score_ms_p95": round(float(np.quantile(score, 0.95) * 1000), 1),
        "alerts": len(alerts), "alert_types": pd.Series([a["event"]["type"] for a in alerts]).value_counts().to_dict(),
        "alert_lag_sim_min_median": round(float(np.median(st.alert_lag_sim_min)), 1) if st.alert_lag_sim_min else None,
        "tick_work_ms_median": round(float(np.median(tw) * 1000), 2),
        "tick_work_ms_p95_without_detect": round(float(np.quantile(tw[tw < 0.5], 0.95) * 1000), 2) if (tw < 0.5).any() else None,
        "max_speed_estimate": round(sim_sec / run_sec, 1),
        "run_sec": round(run_sec, 1), "load_sec": round(load_sec, 1),
    }
    update_metrics("phase7_replay_bench", stats)
    print({k: stats[k] for k in ("messages", "ingest_msgs_per_sec", "required_msgs_per_sec_at_speed", "detect_sec_mean",
                                 "score_ms_mean", "alerts", "max_speed_estimate", "run_sec")})


if __name__ == "__main__":
    main()
