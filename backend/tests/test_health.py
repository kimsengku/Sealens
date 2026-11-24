import os

import pytest
from fastapi.testclient import TestClient

from app.config import load_thresholds
from app.main import app

client = TestClient(app)


def test_health_responds():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["service"] == "sealens-backend"
    assert body["status"] in {"ok", "degraded"}


@pytest.mark.skipif(not os.getenv("SEALENS_REQUIRE_DB"), reason="DB가 있는 환경(docker)에서만 확인")
def test_health_db_connected():
    body = client.get("/health").json()
    assert body["db"]["ok"] is True
    assert body["db"]["postgis"]


def test_thresholds_loaded():
    th = load_thresholds()
    assert th["rendezvous"]["max_distance_m"] == 500
