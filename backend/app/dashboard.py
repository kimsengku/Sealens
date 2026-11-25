"""관제 대시보드용 API: 지도 설정과 재생 시각 기준 KPI·차트 데이터.

재생 중에는 '재생 시작 전 = 일괄 처리 경보(noaa)', '재생 시작 후 = 실시간 경보(live)'를 이어 붙여
'오늘'·'최근 24시간'을 계산한다 (같은 기간을 두 번 세지 않음).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import yaml
from fastapi import APIRouter
from sqlalchemy import text

from .config import load_thresholds
from .db import engine
from .live.service import service

router = APIRouter()
ROOT = Path(os.getenv("SEALENS_ROOT", Path(__file__).resolve().parents[2]))
TYPES = ["dark", "deviation", "loitering", "rendezvous", "static_mismatch"]


@router.get("/map/config")
def map_config() -> dict:
    th = load_thresholds()
    cfg = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
    routes = json.loads((ROOT / "ml" / "artifacts" / "routes_noaa.geojson").read_text(encoding="utf-8"))
    routes.pop("frame", None)
    d = th["dashboard"]
    return {"bbox": cfg["noaa"]["bbox"], "region_name": d["region_name"], "time_zone_label": d["time_zone_label"],
            "utc_offset_hours": th["risk"]["utc_offset_hours"], "focus_zone": d["focus_zone"], "routes": routes}


def _window() -> tuple[pd.Timestamp, pd.Timestamp | None]:
    st = service.status()
    if st["clock"]:
        return pd.Timestamp(st["clock"]), pd.Timestamp(st["start_clock"])
    with engine.connect() as c:
        rng = c.execute(text("SELECT value FROM kpi WHERE key = 'data_range'")).scalar()
    end = pd.Timestamp(rng["end"]) if rng else pd.Timestamp.now(tz="UTC")
    return (end.tz_localize("UTC") if end.tzinfo is None else end), None


@router.get("/stats/live")
def stats_live() -> dict:
    th = load_thresholds()
    clock, start = _window()
    off = pd.Timedelta(hours=th["risk"]["utc_offset_hours"])
    day0 = (clock + off).normalize() - off            # 현지 시각 오늘 0시 (UTC)
    lo = min(day0 - pd.Timedelta(days=1), clock - pd.Timedelta(hours=24))
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT e.type, e.end_ts FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE a.risk >= :r AND e.end_ts > :lo AND e.end_ts <= :clock
              AND ((a.source = 'noaa' AND (CAST(:start AS TIMESTAMPTZ) IS NULL OR e.end_ts <= CAST(:start AS TIMESTAMPTZ)))
                   OR (a.source = 'live' AND CAST(:start AS TIMESTAMPTZ) IS NOT NULL))"""),
            {"r": th["dashboard"]["min_risk"], "lo": lo, "clock": clock,
             "start": None if start is None else start}).fetchall()
        model = c.execute(text("SELECT value FROM kpi WHERE key = 'model'")).scalar()
    df = pd.DataFrame(rows, columns=["type", "end_ts"])
    df["end_ts"] = pd.to_datetime(df["end_ts"], utc=True)
    today = df[df["end_ts"] > day0]
    prev = df[(df["end_ts"] > day0 - pd.Timedelta(days=1)) & (df["end_ts"] <= clock - pd.Timedelta(days=1))]
    hours = pd.date_range((clock - pd.Timedelta(hours=23)).floor("h"), clock.floor("h"), freq="h")
    last24 = df[df["end_ts"] > hours[0]]
    hourly = []
    for h in hours:
        g = last24[last24["end_ts"].dt.floor("h") == h]
        counts = {t: int((g["type"] == t).sum()) for t in TYPES}
        hourly.append({"hour": h.isoformat(), "local_hour": int((h + off).hour), "count": int(len(g)), **counts})
    st = service.status()
    return {
        "clock": clock.isoformat(), "start_clock": None if start is None else start.isoformat(),
        "local_date": str((clock + off).date()), "running": st["running"],
        "monitored_vessels": st["active_vessels"] if st["running"] else None,
        "alerts_today": int(len(today)), "alerts_same_time_prev_day": int(len(prev)),
        "by_type_today": {t: int((today["type"] == t).sum()) for t in TYPES},
        "hourly": hourly, "model": model,
    }
