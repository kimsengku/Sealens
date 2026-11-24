"""실시간 재생 엔진·WebSocket 테스트 (모델 없이 가짜 scorer 사용)."""
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.live.engine import LiveEngine, Replay, alert_message
from app.main import app
from app.rules import Context

T0 = pd.Timestamp("2023-01-07 00:00", tz="UTC")
BBOX = {"lat_min": 33.0, "lat_max": 34.0, "lon_min": -119.0, "lon_max": -118.0}
CFG = {"buffer_hours": 6, "detect_every_min": 10, "rescore_risk_delta": 10, "min_alert_risk": 50}


def tracks():
    rows = []
    for v, lat in (("C-0001", 33.4), ("C-0002", 33.6)):
        for k in range(-60, 120):  # 시작 3시간 전부터 6시간 뒤까지 3분 간격
            rows.append({"masked_id": v, "trip_id": 1 if v == "C-0001" else 2, "ts": T0 + pd.Timedelta(minutes=3 * k),
                         "lat": lat, "lon": -118.8 + 0.002 * k, "sog": 12.0, "cog": 90.0, "heading": np.nan,
                         "vessel_type": 70.0, "length": 150.0, "width": 20.0, "draft": 5.0})
    df = pd.DataFrame(rows)
    # C-0002: 시작 30분 뒤부터 60분 신호 소실
    gap = (df["masked_id"] == "C-0002") & df["ts"].between(T0 + pd.Timedelta(minutes=33), T0 + pd.Timedelta(minutes=90))
    return df[~gap].reset_index(drop=True)


class FakeScorer:
    def __init__(self):
        self.calls = 0

    def build_alert(self, ev, *args):
        self.calls += 1
        return {"risk": 90, "level": "very_high", "alert": True, "probability": 0.9, "method": "fake", "shap": [],
                "summary": f"{ev['vessels'][0]} 테스트", "details": {}}


def test_replay_advances_clock_and_slices_in_time_order():
    r = Replay(tracks(), T0)
    hist = r.history(1)
    assert hist["ts"].max() <= T0 and hist["ts"].min() > T0 - pd.Timedelta(hours=1)
    b = r.advance(8 * 60)   # ×8 배속으로 60초 = 8분
    assert r.clock == T0 + pd.Timedelta(minutes=8)
    assert b["ts"].between(T0, r.clock, inclusive="right").all()
    assert len(b) == 2 * 2  # 두 선박 × 3분 간격 2개(3분, 6분)


def test_engine_feed_tracks_latest_and_changes():
    e = LiveEngine(Context(bbox=BBOX), FakeScorer(), pd.DataFrame(), CFG)
    r = Replay(tracks(), T0)
    e.feed(r.advance(600), r.clock)
    ch = e.take_changes()
    assert {c["id"] for c in ch} == {"C-0001", "C-0002"}
    assert e.take_changes() == []
    assert e.active_vessels(r.clock) == 2


def test_engine_detects_dark_once_and_does_not_resend():
    scorer = FakeScorer()
    e = LiveEngine(Context(bbox=BBOX), scorer, pd.DataFrame(), CFG)
    r = Replay(tracks(), T0)
    e.feed(r.history(6), T0)
    sent = []
    while r.clock < T0 + pd.Timedelta(hours=3):
        e.feed(r.advance(480), r.clock)
        if e.due(r.clock):
            sent.extend(e.detect(r.clock))
    dark = [s for s in sent if s["event"]["type"] == "dark"]
    assert len(dark) == 1 and dark[0]["event"]["vessels"] == ["C-0002"]
    assert e.stats.detect_runs == 12  # 8분 단위 진행 → 10분 경과 시점마다(16분 간격) 3시간 동안 12회
    assert e.stats.alert_lag_sim_min == [11.0]  # 재수신 후 다음 탐지 주기에 경보
    msg = alert_message(dark[0]["event"], dark[0]["alert"], 7)
    assert msg["id"] == 7 and msg["risk"] == 90 and msg["type_name"] == "AIS 신호 소실"


def test_websocket_snapshot_and_ping():
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot" and "status" in snap and "vessels" in snap
        ws.send_text("ping:123.5")
        assert ws.receive_json() == {"type": "pong", "t": "123.5"}
    st = client.get("/replay/status").json()
    assert {"running", "clock", "speed", "alerts"} <= set(st)
