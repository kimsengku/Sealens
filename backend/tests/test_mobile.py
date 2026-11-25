"""모바일 앱 API·Web Push 테스트."""
import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mobile import where

need_db = pytest.mark.skipif(not os.getenv("SEALENS_REQUIRE_DB"), reason="DB가 있는 환경(docker)에서만 확인")
client = TestClient(app)


def test_where_names_nearest_place_direction_and_distance():
    # 롱비치항(33.75, -118.21)에서 남동쪽 약 9NM (가장 가까운 기준점이 롱비치항인 위치)
    assert where(33.65, -118.06).startswith("롱비치항 남동 ")
    assert where(33.75, -118.21) == "롱비치항 인근"
    s = where(34.40 + 0.2, -119.69)  # 샌타바버라 북쪽 12NM
    assert s.startswith("샌타바버라 북 ") and s.endswith("NM")


@need_db
def test_push_key_and_subscription_roundtrip():
    key = client.get("/push/public-key").json()["key"]
    assert len(key) == 87  # 비압축 P-256 공개키 65바이트 → base64url 87자
    sub = {"endpoint": "https://push.example.invalid/test-endpoint", "keys": {"p256dh": "x", "auth": "y"}}
    assert client.post("/push/subscribe", json=sub).json()["ok"] is True
    assert client.post("/push/unsubscribe", json={"endpoint": sub["endpoint"]}).json()["ok"] is True


@need_db
def test_mobile_alerts_have_field_info():
    m = client.get("/mobile/alerts").json()
    assert {"alerts", "counts", "total", "unconfirmed"} <= set(m)
    if not m["alerts"]:
        pytest.skip("경보 없음")
    a = m["alerts"][0]
    assert a["where"] and a["vessel_group"]
    d = client.get(f"/mobile/alerts/{a['id']}").json()
    assert d["patrol"]["distance_nm"] > 0 and d["patrol"]["eta_min"] > 0
    assert "current" in d


@need_db
def test_mobile_statuses_accepted():
    a = client.get("/alerts", params={"limit": 1}).json()[0]
    before = a["status"]
    for s in ("dispatched", "vhf"):
        assert client.patch(f"/alerts/{a['id']}", json={"status": s}).json()["status"] == s
    client.patch(f"/alerts/{a['id']}", json={"status": before})
