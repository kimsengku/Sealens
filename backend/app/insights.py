"""이력 검색·통계 요약·설정 조회 API (관제 웹의 이력·통계·설정 메뉴)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import text

from .api import STATUS, TYPE_NAMES
from .config import load_thresholds
from .db import engine

router = APIRouter()
ROOT = Path(os.getenv("SEALENS_ROOT", Path(__file__).resolve().parents[2]))
METRICS = ROOT / "docs" / "results" / "metrics.json"


@router.get("/alerts/search")
def search_alerts(limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0),
                  type: str | None = None, level: str | None = None, status: STATUS | None = None,
                  source: Literal["noaa", "live"] | None = None, vessel: str | None = None,
                  min_risk: int = Query(0, ge=0, le=100),
                  sort: Literal["risk", "time"] = "time") -> dict:
    where = """a.risk >= :r
      AND (CAST(:type AS TEXT) IS NULL OR e.type = CAST(:type AS TEXT))
      AND (CAST(:level AS TEXT) IS NULL OR a.level = CAST(:level AS TEXT))
      AND (CAST(:status AS TEXT) IS NULL OR a.status = CAST(:status AS TEXT))
      AND (CAST(:source AS TEXT) IS NULL OR a.source = CAST(:source AS TEXT))
      AND (CAST(:vessel AS TEXT) IS NULL OR EXISTS (SELECT 1 FROM unnest(e.masked_ids) v WHERE v ILIKE CAST(:vessel AS TEXT)))"""
    p = {"r": min_risk, "type": type, "level": level, "status": status, "source": source,
         "vessel": f"%{vessel.strip()}%" if vessel and vessel.strip() else None, "n": limit, "o": offset}
    order = "a.risk DESC, e.end_ts DESC" if sort == "risk" else "e.end_ts DESC, a.risk DESC"
    with engine.connect() as c:
        total = c.execute(text(f"SELECT count(*) FROM alerts a JOIN events e ON e.id = a.event_id WHERE {where}"), p).scalar()
        rows = c.execute(text(f"""
            SELECT a.id, e.type, e.masked_ids, a.risk, a.level, a.alert, a.status, a.source, e.start_ts, e.end_ts,
                   e.reasons, e.score AS rule_score
            FROM alerts a JOIN events e ON e.id = a.event_id WHERE {where}
            ORDER BY {order} LIMIT :n OFFSET :o"""), p).fetchall()
    items = [{"id": r.id, "type": r.type, "type_name": TYPE_NAMES[r.type], "vessels": list(r.masked_ids), "risk": r.risk,
              "level": r.level, "alert": r.alert, "status": r.status, "source": r.source, "start_ts": r.start_ts,
              "end_ts": r.end_ts, "reasons": list(r.reasons or []), "rule_score": r.rule_score} for r in rows]
    return {"total": total, "items": items}


def _metrics() -> dict:
    try:
        return json.loads(METRICS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@router.get("/stats/overview")
def stats_overview() -> dict:
    """통계 화면: 실측 성능(metrics.json) + 일괄 처리 경보 집계(DB)."""
    m = _metrics()
    off = load_thresholds()["risk"]["utc_offset_hours"]
    with engine.connect() as c:
        daily = c.execute(text("""
            SELECT (e.end_ts + make_interval(hours => :off))::date AS d, e.type, count(*) AS n
            FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE a.source = 'noaa' AND a.risk >= 50 GROUP BY 1, 2 ORDER BY 1"""), {"off": off}).fetchall()
        hist = c.execute(text("""SELECT LEAST(width_bucket(a.risk, 0, 100, 10), 10) AS b, count(*) FROM alerts a
                                 WHERE a.source = 'noaa' GROUP BY 1 ORDER BY 1""")).fetchall()
        by_type = c.execute(text("""
            SELECT e.type, count(*) AS events, count(*) FILTER (WHERE a.risk >= 50) AS ge50,
                   count(*) FILTER (WHERE a.alert) AS alerts, round(avg(e.score)) AS rule_avg, round(avg(a.risk)) AS risk_avg
            FROM alerts a JOIN events e ON e.id = a.event_id WHERE a.source = 'noaa' GROUP BY 1""")).fetchall()
        status = dict(c.execute(text("SELECT status, count(*) FROM alerts GROUP BY 1")).fetchall())
    days: dict[str, dict] = {}
    for d, t, n in daily:
        days.setdefault(str(d), {"date": str(d), **{k: 0 for k in TYPE_NAMES}})[t] = int(n)
    p5 = m.get("phase5_evaluation", {})
    return {
        "data": {k: m.get("phase2_noaa", {}).get(k) for k in ("rows_total", "rows_final", "vessels_final", "trips",
                                                              "time_start", "time_end", "region")},
        "routes": {"count": m.get("phase3_routes", {}).get("routes_total"),
                   "holdout_inside": m.get("phase3_routes", {}).get("holdout", {}).get("corridor", {}).get("all", {}).get("inside_ratio")},
        "detection": p5.get("detection", {}), "best_method": p5.get("best_method"),
        "per_type_recall": p5.get("best_per_type", {}), "windows": p5.get("windows", {}),
        "seeds": [{"seed": s, "f1": m.get(f"phase5_seed_{s}", {}).get("detection", {}).get("hybrid_gbm(supervised)", {}).get("f1")}
                  for s in (7, 2026)],
        "lstm": p5.get("lstm", {}),
        "realtime": {"ingest_msgs_per_sec": m.get("phase7_replay_bench", {}).get("ingest_msgs_per_sec"),
                     "detect_sec_mean": m.get("phase7_replay_bench", {}).get("detect_sec_mean"),
                     "score_ms_mean": m.get("phase7_replay_bench", {}).get("score_ms_mean"),
                     "max_speed_estimate": m.get("phase7_replay_bench", {}).get("max_speed_estimate"),
                     "ws_rtt_ms_median": m.get("phase7_ws_e2e", {}).get("ws_rtt_ms_median")},
        "daily": list(days.values()),
        "risk_hist": [{"bin": f"{(int(b) - 1) * 10}~{int(b) * 10 - (0 if int(b) == 10 else 1)}", "count": int(n)} for b, n in hist],
        "by_type": [{"type": r.type, "type_name": TYPE_NAMES[r.type], "events": r.events, "ge50": r.ge50, "alerts": r.alerts,
                     "rule_avg": int(r.rule_avg or 0), "risk_avg": int(r.risk_avg or 0)} for r in by_type],
        "status": status,
        "measured_at": p5.get("measured_at"),
    }


@router.get("/config/thresholds")
def thresholds() -> dict:
    """현재 탐지 임계값 (읽기 전용 — 바꾸려면 backend/app/config/thresholds.yaml 수정 후 재시작)."""
    return load_thresholds()
