import numpy as np
import pandas as pd

from ml import coverage, routes
from ml.geo import LocalFrame, angle_diff, point_to_polyline

FRAME = LocalFrame(33.5, -118.5)
CFG = {"groups": ["C"], "min_sog_kn": 3.0, "resample_sec": 60, "heading_weight_nm": 5.0,
       "min_cluster_size": 20, "min_samples": 5, "min_group_points": 50, "bin_nm": 1.0,
       "min_bin_points": 3, "width_quantile": 0.9, "min_width_nm": 0.3, "max_heading_diff_deg": 45,
       "min_route_vessels": 3}


def test_local_frame_roundtrip_and_scale():
    x, y = FRAME.to_xy([33.5, 33.6], [-118.5, -118.5])
    assert np.allclose(y, [0, 6.0])  # 위도 0.1도 = 6NM
    lat, lon = FRAME.to_latlon(x, y)
    assert np.allclose(lat, [33.5, 33.6]) and np.allclose(lon, [-118.5, -118.5])


def test_point_to_polyline_distance_and_bearing():
    line = np.array([[0.0, 0.0], [0.0, 10.0]])  # 북쪽으로 가는 선
    d, bearing = point_to_polyline([2.0, 0.0], [5.0, 12.0], line)
    assert np.allclose(d, [2.0, 2.0])
    assert np.allclose(bearing, [0.0, 0.0])


def test_angle_diff_wraps():
    assert angle_diff(350, 10) == 20
    assert angle_diff(0, 180) == 180


def synthetic_lane(n_vessels=5, course=90.0, lat=33.5, offset_nm=0.0, seed=0):
    """동쪽(또는 서쪽)으로 가는 여러 척의 직선 항적."""
    rng = np.random.default_rng(seed)
    rows = []
    for v in range(n_vessels):
        xs = np.linspace(-10, 10, 60) if course == 90 else np.linspace(10, -10, 60)
        ys = offset_nm + rng.normal(0, 0.1, len(xs))
        la, lo = FRAME.to_latlon(xs, ys)
        for k, (a, b) in enumerate(zip(la, lo)):
            rows.append({"masked_id": f"C-{v + 1 + (100 if course != 90 else 0):04d}", "trip_id": v + (100 if course != 90 else 0),
                         "ts": pd.Timestamp("2023-01-01", tz="UTC") + pd.Timedelta(minutes=k),
                         "lat": a, "lon": b, "sog": 12.0, "cog": course})
    return pd.DataFrame(rows)


def test_two_opposite_lanes_are_separated_and_deviation_measured():
    df = pd.concat([synthetic_lane(course=90.0, offset_nm=0.0), synthetic_lane(course=270.0, offset_nm=1.0, seed=1)])
    pts = routes.prepare_points(df, CFG)
    found, stats = routes.fit_routes(pts, FRAME, CFG)
    assert stats["C"]["clusters"] == 2
    assert sorted(round(r.course) for r in found) == [90, 270]

    model = routes.RouteModel(found, FRAME, 45)
    lat, lon = FRAME.to_latlon(np.array([0.0, 0.0]), np.array([0.0, 3.0]))
    dev = model.deviation(lat, lon, [90.0, 90.0], "C")
    assert dev["deviation_nm"].iloc[0] < 0.2           # 동향 차선 위
    assert 2.7 < dev["deviation_nm"].iloc[1] < 3.3      # 동향 차선에서 3NM 벗어남 (서향 차선은 방향이 달라 비교 제외)


def test_single_vessel_cluster_is_not_a_route():
    df = synthetic_lane(n_vessels=1)
    pts = routes.prepare_points(df, {**CFG, "min_group_points": 10})
    found, stats = routes.fit_routes(pts, FRAME, {**CFG, "min_group_points": 10})
    assert found == []


def test_coverage_classification():
    cfg = {"min_msgs": 50, "min_vessels": 3, "good_max_gap_rate": 0.05, "good_max_median_interval_sec": 360}
    cells = pd.DataFrame({
        "n_msgs": [100, 100, 10], "n_vessels": [5, 5, 1],
        "gap_rate": [0.01, 0.30, 0.0], "median_interval_sec": [60, 60, 60],
    })
    assert list(coverage.classify(cells, cfg)) == ["good", "poor", "unknown"]


def test_coverage_map_lookup():
    bbox = {"lat_min": 33.0, "lat_max": 34.0, "lon_min": -119.0, "lon_max": -118.0}
    cells = pd.DataFrame({"ci": [0], "cj": [0], "status": ["good"]})
    cmap = coverage.CoverageMap(cells, bbox, 0.05)
    assert list(cmap.status([33.01, 33.5], [-118.99, -118.5])) == ["good", "unknown"]
