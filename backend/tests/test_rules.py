"""합성 항적으로 탐지 규칙 5종이 패턴을 잡고, 정상 행동에는 조용한지 확인."""
import numpy as np
import pandas as pd
import pytest

from app.config import load_thresholds
from app.rules import Context, detect_all
from app.rules import dark, deviation, loitering, rendezvous, static

BBOX = {"lat_min": 33.0, "lat_max": 34.0, "lon_min": -119.0, "lon_max": -118.0}
LAT0, LON0 = 33.5, -118.5
K = 60.0 * np.cos(np.radians(LAT0))  # 경도 1도 = K NM
TH = load_thresholds()
T0 = pd.Timestamp("2023-01-01 00:00", tz="UTC")


def xy_to_latlon(x_nm, y_nm):
    return LAT0 + np.asarray(y_nm) / 60.0, LON0 + np.asarray(x_nm) / K


def track(vid, minutes, x_nm, y_nm, sog, cog, vessel_type=70.0, length=150.0):
    lat, lon = xy_to_latlon(x_nm, y_nm)
    n = len(minutes)
    return pd.DataFrame({
        "masked_id": vid, "trip_id": hash(vid) % 1000, "ts": [T0 + pd.Timedelta(minutes=float(m)) for m in minutes],
        "lat": lat, "lon": lon, "sog": np.broadcast_to(np.asarray(sog, dtype=float), n).copy(),
        "cog": np.broadcast_to(np.asarray(cog, dtype=float), n).copy(),
        "heading": np.nan, "vessel_type": vessel_type, "length": length, "width": 20.0, "draft": 5.0,
    })


def straight(vid, start_min, n, x0, y0, sog_kn=12.0, cog=90.0, every_min=3, **kw):
    minutes = start_min + np.arange(n) * every_min
    dist = sog_kn * (np.arange(n) * every_min) / 60.0
    x = x0 + dist * np.sin(np.radians(cog))
    y = y0 + dist * np.cos(np.radians(cog))
    return track(vid, minutes, x, y, sog_kn, cog, **kw)


class Cov:
    def __init__(self, status="good"):
        self.s = status

    def status(self, lat, lon):
        return np.full(len(np.atleast_1d(lat)), self.s, dtype=object)


class Anch:
    def __init__(self, inside=False):
        self.inside = inside

    def contains(self, lat, lon):
        return np.full(len(np.atleast_1d(lat)), self.inside, dtype=bool)


def ctx(**kw):
    return Context(bbox=BBOX, **kw)


# ---------- 1. 신호 소실 ----------
def dark_track(gap_min=47, reappear_offset_nm=6.0, sog_before=3.0):
    before = straight("C-0217", 0, 20, -10, 0, sog_kn=12.0)
    before.loc[before.index[-3:], "sog"] = sog_before  # 소실 직전 감속
    t_gap = before["ts"].iloc[-1] + pd.Timedelta(minutes=gap_min)
    last = before.iloc[-1]
    pred_x = (last["lon"] - LON0) * K + sog_before * gap_min / 60
    after = straight("C-0217", (t_gap - T0).total_seconds() / 60, 10, pred_x, reappear_offset_nm, sog_kn=12.0)
    return pd.concat([before, after], ignore_index=True)


def test_dark_detected_with_reasons_in_good_coverage():
    ev = dark.detect(dark_track(), ctx(coverage=Cov("good")), TH["dark_activity"])
    assert len(ev) == 1
    e = ev[0]
    assert 46 <= e.details["gap_min"] <= 48
    assert e.details["pred_error_nm"] > 5
    assert any("수신 양호" in r for r in e.reasons)
    assert any("감속" in r for r in e.reasons)


def test_dark_scores_lower_in_poor_coverage():
    good = dark.detect(dark_track(), ctx(coverage=Cov("good")), TH["dark_activity"])[0].score
    poor = dark.detect(dark_track(), ctx(coverage=Cov("poor")), TH["dark_activity"])[0].score
    assert poor < good


def test_dark_ignores_short_gap_moored_vessel_and_edge():
    assert dark.detect(dark_track(gap_min=10), ctx(), TH["dark_activity"]) == []
    moored = track("C-0001", [0, 3, 6, 60, 63], [0] * 5, [0] * 5, 0.0, 0.0)
    assert dark.detect(moored, ctx(), TH["dark_activity"]) == []
    edge = dark_track()
    edge["lat"] = BBOX["lat_max"] - 0.01  # 가장자리 0.6NM
    assert dark.detect(edge, ctx(), TH["dark_activity"]) == []


# ---------- 2. 접선 ----------
def drifting(vid, minutes, x, y, vessel_type):
    m = np.arange(0, minutes, 3)
    return track(vid, m, x + 0.01 * np.sin(m / 10), y + 0.01 * np.cos(m / 10), 0.5, 0.0, vessel_type=vessel_type)


def test_rendezvous_detected_for_fishing_and_tanker():
    df = pd.concat([drifting("F-1180", 75, 0, 0, 30.0), drifting("T-0553", 75, 0.1, 0, 80.0)])
    ev = rendezvous.detect(df, ctx(), TH["rendezvous"])
    assert len(ev) == 1
    e = ev[0]
    assert set(e.vessels) == {"F-1180", "T-0553"}
    assert (e.end_ts - e.start_ts) >= pd.Timedelta(minutes=70)
    assert any("어선-화물/유조선" in r for r in e.reasons)


@pytest.mark.parametrize("case", ["far", "short", "anchorage", "tug"])
def test_rendezvous_not_detected(case):
    a = drifting("F-1180", 75, 0, 0, 30.0)
    b = drifting("T-0553", 75, 0.1, 0, 80.0)
    c = ctx()
    if case == "far":
        b = drifting("T-0553", 75, 2.0, 0, 80.0)          # 약 3.7km
    elif case == "short":
        a, b = drifting("F-1180", 20, 0, 0, 30.0), drifting("T-0553", 20, 0.1, 0, 80.0)
    elif case == "anchorage":
        c = ctx(anchorage=Anch(True))
    elif case == "tug":
        b = drifting("G-0001", 75, 0.1, 0, 52.0)          # 예인선 정상 접촉
    assert rendezvous.detect(pd.concat([a, b]), c, TH["rendezvous"]) == []


# ---------- 3. 항로 이탈 ----------
@pytest.fixture
def route_ctx():
    from ml.geo import LocalFrame
    from ml.routes import Route, RouteModel
    frame = LocalFrame(LAT0, LON0)
    lane = Route("C-00", "C", 0, 90.0, 0.5, 100, 10, np.array([[-30.0, 0.0], [30.0, 0.0]]))
    return ctx(route_model=RouteModel([lane], frame, 45))


def test_deviation_detected_when_off_lane_for_long(route_ctx):
    off = straight("B-0094", 0, 10, -10, 2.8, sog_kn=12.0, cog=90.0)  # 2.8NM 벗어나 27분
    off["masked_id"] = "C-0094"
    ev = deviation.detect(off, route_ctx, TH["deviation"])
    assert len(ev) == 1
    assert 2.7 < ev[0].details["max_deviation_nm"] < 2.9


def test_deviation_quiet_on_lane_far_from_routes_or_brief(route_ctx):
    on = straight("C-0001", 0, 10, -10, 0.2)
    far = straight("C-0002", 0, 10, -10, 15.0)       # 주변에 항로 없음
    brief = straight("C-0003", 0, 4, -10, 2.8)       # 9분
    leisure = straight("Y-0001", 0, 10, -10, 2.8)    # 대상 선종 아님
    for df in (on, far, brief, leisure):
        assert deviation.detect(df, route_ctx, TH["deviation"]) == []


# ---------- 4. 배회 ----------
def circling(vid, hours=3.0, radius_nm=0.5, sog=3.0, vessel_type=70.0):
    m = np.arange(0, hours * 60, 3)
    period = 2 * np.pi * radius_nm / sog * 60  # 한 바퀴(분)
    ang = 2 * np.pi * m / period
    return track(vid, m, radius_nm * np.cos(ang), radius_nm * np.sin(ang), sog, (np.degrees(ang) + 180) % 360,
                 vessel_type=vessel_type)


def test_loitering_detected():
    ev = loitering.detect(circling("K-2271", vessel_type=0.0).assign(masked_id="X-2271"), ctx(), TH["loitering"])
    assert len(ev) == 1
    assert (ev[0].end_ts - ev[0].start_ts) >= pd.Timedelta(hours=2.5)


def test_loitering_quiet_for_anchored_transit_or_anchorage():
    anchored = track("C-0001", np.arange(0, 180, 3), np.zeros(60), np.zeros(60), 0.0, 0.0)
    transit = straight("C-0002", 0, 60, -20, 0)
    assert loitering.detect(anchored, ctx(), TH["loitering"]) == []
    assert loitering.detect(transit, ctx(), TH["loitering"]) == []
    assert loitering.detect(circling("C-0003"), ctx(anchorage=Anch(True)), TH["loitering"]) == []


def test_loitering_fishing_vessel_scored_lower():
    other = loitering.detect(circling("X-0001", vessel_type=0.0), ctx(), TH["loitering"])[0].score
    fishing = loitering.detect(circling("F-0001", vessel_type=30.0), ctx(), TH["loitering"])[0].score
    assert fishing < other


# ---------- 5. 정적정보 불일치 ----------
def test_static_mismatch_reasons():
    short_cargo = straight("C-0310", 0, 40, -10, 0, length=15.0)
    type_change = straight("C-0311", 0, 40, -10, 0)
    type_change.loc[type_change.index[20:], "vessel_type"] = 30.0
    fishing_like = circling("C-0312", hours=6, radius_nm=0.3, sog=3.0)
    normal = straight("C-0313", 0, 40, -10, 0)
    ev = {e.vessels[0]: e for e in static.detect(pd.concat([short_cargo, type_change, fishing_like, normal]),
                                                  ctx(), TH["static_mismatch"])}
    assert set(ev) == {"C-0310", "C-0311", "C-0312"}
    assert any("길이" in r for r in ev["C-0310"].reasons)
    assert any("선종 코드 변경" in r for r in ev["C-0311"].reasons)
    assert any("조업" in r for r in ev["C-0312"].reasons)


# ---------- 전체 ----------
def test_detect_all_returns_frame_with_all_columns(route_ctx):
    df = pd.concat([dark_track(), drifting("F-1180", 75, 20, 20, 30.0), drifting("T-0553", 75, 20.1, 20, 80.0)])
    out = detect_all(df, route_ctx)
    assert {"dark", "rendezvous"} <= set(out["type"])
    assert out["score"].between(0, 100).all()
    assert {"type", "vessels", "start_ts", "end_ts", "lat", "lon", "score", "reasons", "details"} <= set(out.columns)
