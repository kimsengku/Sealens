import numpy as np
import pandas as pd

from ml.data import clean

CFG = {"max_sog_kn": 50.0, "valid_mmsi_min": 200000000, "valid_mmsi_max": 799999999}


def raw_rows(rows):
    base = {"VesselName": "X", "IMO": None, "CallSign": None, "VesselType": 70, "Status": 0,
            "Length": 100, "Width": 20, "Draft": 5, "Cargo": 70, "TransceiverClass": "A",
            "COG": 90.0, "Heading": 90.0, "SOG": 10.0}
    return pd.DataFrame([{**base, **r} for r in rows])


def track(mmsi, times, lats, lons, sog=10.0):
    return pd.DataFrame({
        "mmsi": mmsi, "ts": pd.to_datetime(times, utc=True), "lat": lats, "lon": lons,
        "sog": sog, "cog": 90.0, "heading": 90.0, "vessel_type": 70.0, "status": 0.0,
        "length": 100.0, "width": 20.0, "draft": 5.0,
    })


def test_normalize_converts_not_available_values():
    df = clean.normalize(raw_rows([
        {"MMSI": 366000001, "BaseDateTime": "2023-01-01T00:00:00", "LAT": 33.0, "LON": -118.0,
         "Heading": 511.0, "COG": 360.0, "SOG": 102.3, "Length": 0},
    ]))
    assert np.isnan(df.loc[0, "heading"])
    assert np.isnan(df.loc[0, "cog"])
    assert np.isnan(df.loc[0, "sog"])
    assert np.isnan(df.loc[0, "length"])
    assert str(df["ts"].dt.tz) == "UTC"


def test_drop_invalid_removes_bad_mmsi_position_speed_and_duplicates():
    t = ["2023-01-01T00:00:00", "2023-01-01T00:00:00", "2023-01-01T00:01:00",
         "2023-01-01T00:02:00", "2023-01-01T00:03:00"]
    df = pd.concat([
        track(366000001, t[:2], [33.0, 33.0], [-118.0, -118.0]),        # 중복 1건
        track(3669999, [t[2]], [33.0], [-118.0]),                        # 기지국 등 잘못된 MMSI
        track(366000001, [t[3]], [0.0], [0.0]),                          # (0,0) 위치
        track(366000001, [t[4]], [33.0], [-118.0], sog=80.0),           # 속력 초과
    ], ignore_index=True)
    out, stats = clean.drop_invalid(df, CFG)
    assert len(out) == 1
    assert stats == {"removed_invalid_mmsi": 1, "removed_invalid_position": 1,
                     "removed_sog_over_max": 1, "removed_duplicates": 1}


def test_remove_spikes_drops_single_jump_but_keeps_real_motion():
    times = pd.date_range("2023-01-01", periods=5, freq="1min")
    lats = [33.0, 33.002, 34.0, 33.006, 33.008]  # 세 번째 점만 60NM 튐
    df = track(366000001, times, lats, [-118.0] * 5)
    out, stats = clean.remove_spikes(df, 60.0)
    assert stats["removed_position_spikes"] == 1
    assert 34.0 not in out["lat"].tolist()
    assert len(out) == 4


def test_split_trips_on_long_gap_and_drops_short_trips():
    t1 = pd.date_range("2023-01-01 00:00", periods=12, freq="1min")
    t2 = pd.date_range("2023-01-01 05:00", periods=12, freq="1min")  # 3시간 넘는 공백 → 새 항해
    t3 = pd.date_range("2023-01-01 10:00", periods=3, freq="1min")   # 너무 짧은 항해
    times = list(t1) + list(t2) + list(t3)
    df = track(366000001, times, [33.0] * len(times), [-118.0] * len(times))
    out, stats = clean.split_trips(df, gap_hours=3.0, min_points=10)
    assert stats["trips"] == 2
    assert stats["removed_short_trip_points"] == 3
    assert sorted(out["trip_id"].unique()) == [0, 1]


def test_short_gap_stays_inside_trip_for_dark_activity_detection():
    times = list(pd.date_range("2023-01-01 00:00", periods=10, freq="1min")) + \
        list(pd.date_range("2023-01-01 00:57", periods=10, freq="1min"))  # 47분 공백
    df = track(366000001, times, [33.0] * 20, [-118.0] * 20)
    _, stats = clean.split_trips(df, gap_hours=3.0, min_points=10)
    assert stats["trips"] == 1


def test_masking_hides_mmsi_and_uses_type_prefix():
    df = pd.concat([
        track(366000001, pd.date_range("2023-01-01", periods=3, freq="1min"), [33.0] * 3, [-118.0] * 3),
        track(366000002, pd.date_range("2023-01-01", periods=3, freq="1min"), [33.0] * 3, [-118.0] * 3),
    ], ignore_index=True)
    df.loc[df["mmsi"] == 366000002, "vessel_type"] = 80.0
    df["trip_id"] = (df["mmsi"] == 366000002).astype(int)
    vessels = clean.build_vessel_table(df, "test-salt")
    out = clean.apply_masking(df, vessels)
    assert "mmsi" not in out.columns
    assert set(out["masked_id"]) == {"C-0001", "T-0001"}
    assert out["mmsi_hash"].str.len().eq(16).all()
    assert "366000001" not in "".join(out["mmsi_hash"])


def test_type_group_mapping():
    assert clean.type_group(30)[0] == "F"
    assert clean.type_group(75)[0] == "C"
    assert clean.type_group(84)[0] == "T"
    assert clean.type_group(None)[0] == "X"
    assert clean.type_group(99)[0] == "X"
