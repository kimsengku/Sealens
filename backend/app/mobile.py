"""모바일 알림 앱(목업 3)용 API: 현장에서 읽기 쉬운 위치 표기·기지 거리·도착 예상을 붙인 경보."""
from __future__ import annotations

import math

from fastapi import APIRouter, Query
from sqlalchemy import text

from .api import TYPE_NAMES, get_alert
from .config import load_thresholds
from .db import engine
from .live.service import service

router = APIRouter()
DIRS = ["북", "북동", "동", "남동", "남", "남서", "서", "북서"]


def _nm(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(a))


def where(lat: float, lon: float) -> str:
    """가장 가까운 기준점 기준 '롱비치항 남서 18NM'."""
    places = load_thresholds()["mobile"]["places"]
    best = min(places, key=lambda p: _nm(p["lat"], p["lon"], lat, lon))
    d = _nm(best["lat"], best["lon"], lat, lon)
    if d < 1:
        return f"{best['name']} 인근"
    brg = (math.degrees(math.atan2((lon - best["lon"]) * math.cos(math.radians(lat)), lat - best["lat"])) + 360) % 360
    return f"{best['name']} {DIRS[int((brg + 22.5) // 45) % 8]} {d:.0f}NM"


def _group_name(vid: str) -> str:
    from .scoring.labels import GROUP_NAMES
    return GROUP_NAMES.get(vid[0], "기타")


@router.get("/mobile/alerts")
def mobile_alerts(limit: int = Query(50, ge=1, le=200), min_risk: int = 50) -> dict:
    """재생 중이면 실시간 경보, 아니면 전체 경보. 목록·유형별 개수·미확인 개수."""
    src = "live" if service.running or service.alerts_sent else None
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT a.id, e.type, e.masked_ids, a.risk, a.level, a.status, e.end_ts,
                   ST_Y(e.geom::geometry) AS lat, ST_X(e.geom::geometry) AS lon, e.reasons, e.details, a.summary
            FROM alerts a JOIN events e ON e.id = a.event_id
            WHERE a.risk >= :r AND (CAST(:s AS TEXT) IS NULL OR a.source = CAST(:s AS TEXT))
            ORDER BY e.end_ts DESC, a.risk DESC LIMIT :n"""), {"r": min_risk, "s": src, "n": limit}).fetchall()
    items = []
    for r in rows:
        m = r._mapping
        d = m["details"] or {}
        extra = ""
        if m["type"] == "dark":
            extra = f"{d.get('gap_min', 0):.0f}분 공백"
        elif m["type"] == "rendezvous":
            extra = f"{d.get('min_distance_m', 0):.0f}m 이내"
        elif m["type"] == "deviation":
            extra = f"편차 {d.get('max_deviation_nm', 0):.1f}NM"
        elif m["type"] == "loitering":
            extra = f"반경 {d.get('extent_nm', 0) / 2:.1f}NM 선회"
        items.append({"id": m["id"], "type": m["type"], "type_name": TYPE_NAMES[m["type"]], "vessels": list(m["masked_ids"]),
                      "risk": m["risk"], "level": m["level"], "status": m["status"], "end_ts": m["end_ts"],
                      "lat": m["lat"], "lon": m["lon"], "where": where(m["lat"], m["lon"]),
                      "vessel_group": _group_name(m["masked_ids"][0]), "extra": extra, "summary": m["summary"],
                      "gap_min": d.get("gap_min"), "pred_error_nm": d.get("pred_error_nm")})
    counts = {t: sum(1 for x in items if x["type"] == t) for t in TYPE_NAMES}
    return {"source": src or "all", "clock": service.status()["clock"], "alerts": items, "counts": counts,
            "total": len(items), "unconfirmed": sum(1 for x in items if x["status"] == "new")}


@router.get("/mobile/alerts/{alert_id}")
def mobile_alert(alert_id: int) -> dict:
    d = get_alert(alert_id)
    cfg = load_thresholds()["mobile"]
    base = cfg["patrol_base"]
    v = d["vessels"][0]
    latest = (service.engine.latest.get(v) if service.engine else None) or {}
    lat, lon = latest.get("lat", d["lat"]), latest.get("lon", d["lon"])
    dist = _nm(base["lat"], base["lon"], lat, lon)
    d.update({
        "where": where(d["lat"], d["lon"]),
        "current": {"lat": lat, "lon": lon, "sog": latest.get("sog"), "ts": latest.get("ts"), "live": bool(latest)},
        "patrol": {"name": base["name"], "distance_nm": round(dist, 1), "eta_min": round(dist / base["speed_kn"] * 60)},
    })
    return d
