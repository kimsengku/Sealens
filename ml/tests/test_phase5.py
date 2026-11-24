import numpy as np
import pandas as pd
import pytest

from ml import features, synth

T0 = pd.Timestamp("2023-01-01", tz="UTC")


def trip(n=120, every_min=3, sog=12.0, cog=90.0, vid="C-0001", tid=1):
    m = np.arange(n) * every_min
    lon = -118.5 + sog * m / 60 / (60 * np.cos(np.radians(33.5)))
    return pd.DataFrame({"masked_id": vid, "trip_id": tid, "ts": [T0 + pd.Timedelta(minutes=float(x)) for x in m],
                         "lat": 33.5, "lon": lon, "sog": sog, "cog": cog, "heading": np.nan, "vessel_type": 70.0,
                         "length": 150.0, "width": 20.0, "draft": 5.0})


CFG = {"dark": {"gap_min": [60, 60], "offset_nm": [5.0, 5.0]},
       "deviation": {"dur_min": [40, 40], "offset_nm": [3.0, 3.0]},
       "loitering": {"dur_min": [180, 180], "radius_nm": [0.5, 0.5], "sog_kn": [2.0, 2.0]},
       "rendezvous": {"dur_min": [60, 60], "dist_m": [200, 200]}}


def test_inject_dark_removes_reports_and_shifts_reappearance():
    t = trip()
    new, span, info = synth.inject_dark(t, 40, np.random.default_rng(0), CFG["dark"])
    assert (span[1] - span[0]) == pd.Timedelta(minutes=60)
    inside = new["ts"].between(span[0], span[1], inclusive="neither")
    assert not inside.any()
    after = new[new["ts"] > span[1]]
    assert abs(after["lat"].iloc[0] - 33.5) * 60 == pytest.approx(5.0, abs=0.01)  # 동쪽 진행 → 남북으로 5NM


def test_inject_loitering_inserts_slow_circle_and_shifts_rest():
    t = trip()
    new, span, _ = synth.inject_loitering(t, 40, np.random.default_rng(0), CFG["loitering"])
    seg = new[new["ts"].between(*span, inclusive="neither")]
    assert len(seg) > 50
    assert seg["sog"].median() < 3
    assert new["ts"].max() == t["ts"].max() + pd.Timedelta(minutes=180)


def test_inject_rendezvous_creates_partner_nearby():
    t = trip()
    new, span, info, partner = synth.inject_rendezvous(t, 40, np.random.default_rng(0), CFG["rendezvous"], "F-9001")
    me = new[new["ts"].between(*span)].set_index("ts")
    pt = partner.set_index("ts")
    common = me.index.intersection(pt.index)
    d_nm = np.hypot((me.loc[common, "lat"] - pt.loc[common, "lat"]) * 60,
                    (me.loc[common, "lon"] - pt.loc[common, "lon"]) * 60 * np.cos(np.radians(33.5)))
    assert np.allclose(d_nm * 1852, 200, atol=5)
    assert (partner["masked_id"] == "F-9001").all()


def test_label_windows_positive_ambiguous_negative():
    meta = pd.DataFrame({"trip_id": [1, 1, 1, 2],
                         "start_ts": [T0, T0 + pd.Timedelta(minutes=90), T0 + pd.Timedelta(minutes=300), T0],
                         "end_ts": [T0 + pd.Timedelta(minutes=120), T0 + pd.Timedelta(minutes=210),
                                    T0 + pd.Timedelta(minutes=420), T0 + pd.Timedelta(minutes=120)]})
    labels = pd.DataFrame([{"trip_id": 1, "type": "dark", "start_ts": T0 + pd.Timedelta(minutes=110),
                            "end_ts": T0 + pd.Timedelta(minutes=170)}])
    y, k = synth.label_windows(meta, labels)
    assert y.tolist() == [-1, 1, 0, 0]  # 10분만 겹침 → 애매, 60분 겹침 → 이상
    assert k[1] == "dark"


def test_build_synthetic_balances_types_and_keeps_labels_consistent():
    trips = pd.concat([trip(tid=i, vid=f"C-{i:04d}") for i in range(12)], ignore_index=True)
    out, lab = synth.build_synthetic(trips, 2, CFG, np.random.default_rng(1), ["C", "T", "P", "F", "X"])
    counts = lab["type"].value_counts().to_dict()
    assert counts["dark"] == 2 and counts["deviation"] == 2 and counts["loitering"] == 2
    assert counts["rendezvous"] == 4  # 본선 + 상대 선박
    assert set(lab["trip_id"]) <= set(out["trip_id"])


def test_resample_and_windows_shapes():
    t = trip(n=100, every_min=3)
    t = t.drop(index=range(30, 40))  # 30분 공백
    seq = features.resample(t, 3)
    assert seq["missing"].sum() == 10
    s = features.step_features(seq, 3)
    W = features.make_windows(s, 40, 10, 0.2, 3)
    assert W.X.shape[1:] == (40, len(features.SEQ_FEATURES))
    assert len(W.meta) == len(W.agg) == len(W.X)
    assert W.agg["max_gap_min"].max() == 30


def test_lstm_shapes_and_dead_reckoning():
    torch = pytest.importorskip("torch")
    from ml.models import traj_lstm as L
    m = L.TrajLSTM(hidden=16, layers=1, out_steps=5, step_min=3)
    out = m(torch.zeros(4, 20, L.IN_FEATS))
    assert out.shape == (4, 5, 2)
    assert m(torch.zeros(2, 20, L.IN_FEATS), steps=12).shape == (2, 12, 2)
    dr = L.dead_reckoning(np.array([[12.0, 90.0]]), 4, 3.0)
    assert np.allclose(dr[0, -1], [12 * 12 / 60, 0], atol=1e-9)  # 12분 동안 동쪽 2.4NM
    assert L.ade_fde(dr, dr) == (0.0, 0.0)


def test_lstm_samples_from_straight_track():
    from ml.models import traj_lstm as L
    s = features.step_features(features.resample(trip(n=60), 3), 3)
    X, Y, last = L.make_samples(s, 20, 7, stride=5, step_min=3)
    assert len(X) > 0 and X.shape[1:] == (20, L.IN_FEATS) and Y.shape[1:] == (7, 2)
    dr = L.dead_reckoning(last, 7, 3)
    assert L.ade_fde(dr, Y)[0] < 0.05  # 등속 직선이면 등속 예측이 거의 정확


def test_tae_forward_and_score():
    torch = pytest.importorskip("torch")
    from ml.models import tae
    m = tae.TransformerAE(10, 40, d_model=16, heads=2, layers=1, latent=4)
    x = np.random.default_rng(0).normal(size=(6, 40, 10)).astype(np.float32)
    assert m(torch.from_numpy(x)).shape == (6, 40, 10)
    s, per_feat = tae.score(m, x, "cpu")
    assert s.shape == (6,) and per_feat.shape == (6, 10)
