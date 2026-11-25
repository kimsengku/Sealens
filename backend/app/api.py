"""관제 화면용 REST API: 경보 목록·상세·상태 변경, KPI 요약."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter()

TYPE_NAMES = {"dark": "AIS 신호 소실", "rendezvous": "선박 간 접선 의심", "deviation": "정상 항로 이탈",
              "loitering": "장시간 배회", "static_mismatch": "정적정보 불일치"}
STATUS = Literal["new", "ack", "false_positive", "tracking", "shared", "dispatched", "vhf"]

LIST_SQL = """
SELECT a.id, e.type, e.masked_ids, a.risk, a.level, a.alert, a.status, e.start_ts, e.end_ts,
       ST_Y(e.geom::geometry) AS lat, ST_X(e.geom::geometry) AS lon, e.reasons, a.summary, a.created_at
FROM alerts a JOIN events e ON e.id = a.event_id
WHERE a.risk >= :min_risk
  AND (CAST(:type AS TEXT) IS NULL OR e.type = CAST(:type AS TEXT))
  AND (CAST(:status AS TEXT) IS NULL OR a.status = CAST(:status AS TEXT))
  AND (CAST(:alert_only AS BOOLEAN) = false OR a.alert)
  AND (CAST(:source AS TEXT) IS NULL OR a.source = CAST(:source AS TEXT))
ORDER BY a.risk DESC, e.end_ts DESC
LIMIT :limit
"""


def _row(r) -> dict:
    m = r._mapping
    return {"id": m["id"], "type": m["type"], "type_name": TYPE_NAMES.get(m["type"], m["type"]),
            "vessels": list(m["masked_ids"] or []), "risk": m["risk"], "level": m["level"], "alert": m["alert"],
            "status": m["status"], "start_ts": m["start_ts"], "end_ts": m["end_ts"], "lat": m["lat"], "lon": m["lon"],
            "reasons": list(m["reasons"] or []), "summary": m["summary"], "created_at": m["created_at"]}


@router.get("/alerts")
def list_alerts(limit: int = Query(50, ge=1, le=500), min_risk: int = Query(0, ge=0, le=100),
                type: str | None = None, status: STATUS | None = None, alert_only: bool = False,
                source: Literal["noaa", "live"] | None = None) -> list[dict]:
    with engine.connect() as c:
        rows = c.execute(text(LIST_SQL), {"limit": limit, "min_risk": min_risk, "type": type, "status": status,
                                          "alert_only": alert_only, "source": source}).fetchall()
    return [_row(r) for r in rows]


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: int) -> dict:
    with engine.connect() as c:
        r = c.execute(text("""
            SELECT a.id, e.type, e.masked_ids, a.risk, a.level, a.alert, a.status, e.start_ts, e.end_ts,
                   ST_Y(e.geom::geometry) AS lat, ST_X(e.geom::geometry) AS lon, e.reasons, a.summary, a.created_at,
                   a.probability, a.method, a.shap, a.details, e.score AS rule_score, e.details AS event_details
            FROM alerts a JOIN events e ON e.id = a.event_id WHERE a.id = :id"""), {"id": alert_id}).fetchone()
    if r is None:
        raise HTTPException(404, "경보를 찾을 수 없습니다")
    m = r._mapping
    out = _row(r)
    out.update({"probability": m["probability"], "method": m["method"], "rule_score": m["rule_score"],
                "shap": m["shap"] or [], "event_details": m["event_details"] or {}, **(m["details"] or {})})
    return out


class StatusUpdate(BaseModel):
    status: STATUS


@router.patch("/alerts/{alert_id}")
def update_status(alert_id: int, body: StatusUpdate) -> dict:
    with engine.begin() as c:
        r = c.execute(text("UPDATE alerts SET status = :s, updated_at = now() WHERE id = :id RETURNING id, status"),
                      {"s": body.status, "id": alert_id}).fetchone()
    if r is None:
        raise HTTPException(404, "경보를 찾을 수 없습니다")
    return {"id": r.id, "status": r.status}


@router.get("/stats/summary")
def stats_summary() -> dict:
    """KPI 카드·차트용. '오늘' = 데이터의 마지막 날짜 (과거 데이터 재생이므로)."""
    with engine.connect() as c:
        kpi = {k: v for k, v in c.execute(text("SELECT key, value FROM kpi")).fetchall()}
        rng = kpi.get("data_range") or {}
        last = (date.fromisoformat(rng["end"][:10]) if rng.get("end")
                else c.execute(text("SELECT max(end_ts)::date FROM events")).scalar())
        if last is None:
            return {"kpi": kpi, "today": None}
        per_day = dict(c.execute(text("""
            SELECT e.end_ts::date, count(*) FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE a.alert GROUP BY 1"""), {}).fetchall())
        by_type = dict(c.execute(text("""
            SELECT e.type, count(*) FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE e.end_ts::date = :d AND a.risk >= 50 GROUP BY 1"""), {"d": last}).fetchall())
        hourly = c.execute(text("""
            SELECT date_trunc('hour', e.end_ts) AS h, count(*) AS n,
                   count(*) FILTER (WHERE e.type = 'dark') AS dark,
                   count(*) FILTER (WHERE e.type IN ('rendezvous', 'loitering')) AS rendezvous_loitering,
                   count(*) FILTER (WHERE e.type = 'deviation') AS deviation
            FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE e.end_ts > (SELECT max(end_ts) FROM events) - interval '24 hours' AND a.risk >= 50
            GROUP BY 1 ORDER BY 1""")).fetchall()
    from datetime import timedelta
    prev = last - timedelta(days=1)
    return {
        "today": str(last),
        "monitored_vessels": (kpi.get("monitored_vessels") or {}).get("value"),
        "alerts_today": per_day.get(last, 0), "alerts_prev_day": per_day.get(prev, 0),
        "by_type_today": {t: by_type.get(t, 0) for t in TYPE_NAMES},
        "type_names": TYPE_NAMES,
        "hourly": [{"hour": h.isoformat(), "count": n, "dark": d, "rendezvous_loitering": rl, "deviation": dv}
                   for h, n, d, rl, dv in hourly],
        "model": kpi.get("model"), "data_range": kpi.get("data_range"),
    }


def _jsonable(v):
    return json.loads(json.dumps(v, default=str))
