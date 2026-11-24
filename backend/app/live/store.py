"""이벤트·경보를 PostGIS에 저장 (일괄 처리와 실시간 재생이 함께 사용)."""
from __future__ import annotations

import json

import pandas as pd


def _js(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=lambda o: o.isoformat() if hasattr(o, "isoformat") else
                      (o.tolist() if hasattr(o, "tolist") else str(o)))


def insert_event_alert(cur, ev: dict, a: dict, source: str, created_at=None) -> int:
    cur.execute(
        """INSERT INTO events (type, masked_ids, vessel_ids, start_ts, end_ts, geom, score, reasons, details, source)
           VALUES (%s, %s, %s, %s, %s, ST_GeogFromText(%s), %s, %s, %s, %s) RETURNING id""",
        (ev["type"], list(ev["vessels"]), [], ev["start_ts"], ev["end_ts"], f"SRID=4326;POINT({ev['lon']} {ev['lat']})",
         int(ev["score"]), list(ev["reasons"]), _js(ev.get("details") or {}), source))
    eid = cur.fetchone()[0]
    cur.execute(
        """INSERT INTO alerts (event_id, risk, level, alert, probability, method, shap, summary, details, source, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (eid, a["risk"], a["level"], a["alert"], a["probability"], a["method"], _js(a["shap"]), a["summary"],
         _js(a["details"]), source, created_at or (ev["end_ts"] + pd.Timedelta(minutes=1))))
    return cur.fetchone()[0]


def clear_source(cur, source: str) -> None:
    cur.execute("DELETE FROM alerts WHERE event_id IN (SELECT id FROM events WHERE source = %s)", (source,))
    cur.execute("DELETE FROM events WHERE source = %s", (source,))
