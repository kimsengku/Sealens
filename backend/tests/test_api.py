"""API 테스트: 경보 데이터가 적재된 DB가 있을 때만 (docker + python -m backend.app.scoring.batch 이후)."""
import os

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.skipif(not os.getenv("SEALENS_REQUIRE_DB"), reason="DB가 있는 환경(docker)에서만 확인")
client = TestClient(app)


def test_alert_list_sorted_by_risk_and_filters():
    rows = client.get("/alerts", params={"limit": 20}).json()
    assert rows and [r["risk"] for r in rows] == sorted((r["risk"] for r in rows), reverse=True)
    dark = client.get("/alerts", params={"type": "dark", "limit": 5}).json()
    assert all(r["type"] == "dark" for r in dark)
    assert all(r["alert"] for r in client.get("/alerts", params={"alert_only": True}).json())


def test_alert_detail_has_mockup_fields():
    aid = client.get("/alerts", params={"type": "dark", "limit": 1}).json()[0]["id"]
    d = client.get(f"/alerts/{aid}").json()
    for key in ("tracks", "points", "series", "timeline", "vessel", "shap", "summary", "history"):
        assert key in d, key
    assert d["vessel"]["mmsi"] == "비공개(가명 처리)"
    assert client.get("/alerts/999999999").status_code == 404


def test_status_update_roundtrip():
    aid = client.get("/alerts", params={"limit": 1}).json()[0]["id"]
    before = client.get(f"/alerts/{aid}").json()["status"]
    assert client.patch(f"/alerts/{aid}", json={"status": "false_positive"}).json()["status"] == "false_positive"
    assert client.patch(f"/alerts/{aid}", json={"status": "bogus"}).status_code == 422
    client.patch(f"/alerts/{aid}", json={"status": before})


def test_stats_summary():
    s = client.get("/stats/summary").json()
    assert s["monitored_vessels"] > 0
    assert s["model"]["f1"] >= 0.85
    assert set(s["by_type_today"]) == {"dark", "rendezvous", "deviation", "loitering", "static_mismatch"}
