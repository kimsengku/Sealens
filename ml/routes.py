"""선종별 정상 항로 학습(HDBSCAN) + 항로 이탈 거리 계산.

실행: python -m ml.routes
산출: ml/artifacts/routes_noaa.geojson, docs/results/img/phase3_routes.png,
      metrics.json[phase3_routes], RESULTS.md
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ml.geo import LocalFrame, angle_diff, point_to_polyline

ROOT = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
ARTIFACTS = ROOT / "ml" / "artifacts"
GROUP_NAMES = {"C": "화물·유조선", "T": "유조선", "P": "여객선", "G": "예인·작업선", "F": "어선", "X": "기타·미상"}


def route_groups(cfg: dict) -> list[str]:
    merge = cfg.get("group_merge", {})
    return [g for g in cfg["groups"] if g not in merge]


def group_of(prefix: str, cfg: dict | None = None) -> str:
    """선박 접두어 → 항로 학습 그룹 (예: 유조선 T → C)."""
    return (cfg or CONFIG["routes"]).get("group_merge", {}).get(prefix, prefix)


def circular_mean_deg(deg: np.ndarray) -> float:
    r = np.radians(deg)
    return float((np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean())) + 360) % 360)


def prepare_points(tracks: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """움직이는 점만 남기고, 항해별로 resample_sec마다 한 점으로 줄인다."""
    df = tracks[(tracks["sog"] >= cfg["min_sog_kn"]) & tracks["cog"].notna()].copy()
    df["prefix"] = df["masked_id"].str[0]
    df = df[df["prefix"].isin(cfg["groups"])]
    df["prefix"] = df["prefix"].replace(cfg.get("group_merge", {}))
    bucket = df["ts"].dt.floor(f"{cfg['resample_sec']}s")
    df = df.assign(bucket=bucket).drop_duplicates(["trip_id", "bucket"]).drop(columns="bucket")
    return df.reset_index(drop=True)


@dataclass
class Route:
    route_id: str
    group: str
    cluster_id: int
    course: float
    width_nm: float
    n_points: int
    n_vessels: int
    xy: np.ndarray = field(repr=False)

    def length_nm(self) -> float:
        return float(np.hypot(*np.diff(self.xy, axis=0).T).sum())


def centerline(x: np.ndarray, y: np.ndarray, cog: np.ndarray, cfg: dict) -> np.ndarray | None:
    """군집 점들의 주축을 따라 구간별 중앙값을 이어 중심선을 만든다. 진행 방향 순서로 정렬."""
    pts = np.column_stack([x, y])
    mean = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - mean, full_matrices=False)
    axis = vt[0]
    course = np.radians(circular_mean_deg(cog))
    heading_vec = np.array([np.sin(course), np.cos(course)])
    if axis @ heading_vec < 0:
        axis = -axis
    s = (pts - mean) @ axis
    bins = np.floor((s - s.min()) / cfg["bin_nm"]).astype(int)
    line = []
    for b in np.unique(bins):
        m = bins == b
        if m.sum() >= cfg["min_bin_points"]:
            line.append(np.median(pts[m], axis=0))
    if len(line) < 2:
        return None
    line = np.array(line)
    if len(line) >= 3:  # 3점 이동 중앙값으로 들쭉날쭉함 완화 (양 끝 유지)
        sm = line.copy()
        for i in range(1, len(line) - 1):
            sm[i] = np.median(line[i - 1:i + 2], axis=0)
        line = sm
    return line


def fit_routes(points: pd.DataFrame, frame: LocalFrame, cfg: dict) -> tuple[list[Route], dict]:
    from sklearn.cluster import HDBSCAN  # 학습 시에만 필요 (탐지 런타임은 sklearn 없이 동작)

    routes: list[Route] = []
    stats: dict = {}
    for group in route_groups(cfg):
        g = points[points["prefix"] == group]
        if len(g) < cfg["min_group_points"]:
            stats[group] = {"points": int(len(g)), "skipped": True}
            continue
        x, y = frame.to_xy(g["lat"], g["lon"])
        c = np.radians(g["cog"].to_numpy())
        w = cfg["heading_weight_nm"]
        feats = np.column_stack([x, y, w * np.sin(c), w * np.cos(c)])
        labels = HDBSCAN(min_cluster_size=cfg["min_cluster_size"], min_samples=cfg["min_samples"]).fit_predict(feats)
        n_clusters = 0
        ids = g["masked_id"].to_numpy()
        n_few_vessels = 0
        for cl in sorted(set(labels) - {-1}):
            m = labels == cl
            if pd.Series(ids[m]).nunique() < cfg.get("min_route_vessels", 1):
                n_few_vessels += 1
                continue
            line = centerline(x[m], y[m], g["cog"].to_numpy()[m], cfg)
            if line is None:
                continue
            d, _ = point_to_polyline(x[m], y[m], line)
            width = max(float(np.quantile(d, cfg["width_quantile"])), cfg["min_width_nm"])
            routes.append(Route(
                route_id=f"{group}-{cl:02d}", group=group, cluster_id=int(cl),
                course=circular_mean_deg(g["cog"].to_numpy()[m]), width_nm=width,
                n_points=int(m.sum()), n_vessels=int(pd.Series(g["masked_id"].to_numpy()[m]).nunique()),
                xy=line,
            ))
            n_clusters += 1
        stats[group] = {"points": int(len(g)), "clusters": n_clusters,
                        "dropped_few_vessel_clusters": n_few_vessels,
                        "noise_ratio": round(float((labels == -1).mean()), 4)}
    return routes, stats


class RouteModel:
    """학습된 항로로 점의 항로 이탈 거리(NM)를 계산한다."""

    def __init__(self, routes: list[Route], frame: LocalFrame, max_heading_diff: float):
        self.routes = routes
        self.frame = frame
        self.max_heading_diff = max_heading_diff

    def deviation(self, lat, lon, cog, group: str | None = None) -> pd.DataFrame:
        x, y = self.frame.to_xy(lat, lon)
        cog = np.asarray(cog, dtype="float64")
        cands = [r for r in self.routes if r.group == group] or self.routes
        best_d = np.full(len(x), np.inf)
        best_ratio = np.full(len(x), np.inf)
        best_id = np.full(len(x), None, dtype=object)
        for r in cands:
            d, bearing = point_to_polyline(x, y, r.xy)
            ok = np.isnan(cog) | (angle_diff(bearing, cog) <= self.max_heading_diff)
            d = np.where(ok, d, np.inf)
            better = d < best_d
            best_d[better] = d[better]
            best_ratio[better] = d[better] / r.width_nm
            best_id[better] = r.route_id
        return pd.DataFrame({"deviation_nm": best_d, "width_ratio": best_ratio, "route_id": best_id})


def evaluate_corridor(model: RouteModel, points: pd.DataFrame) -> dict:
    """점이 같은 선종 항로의 차선 폭 안에 들어오는 비율."""
    out = {}
    inside_all, within_all, n_all = 0, 0, 0
    for group, g in points.groupby("prefix"):
        dev = model.deviation(g["lat"], g["lon"], g["cog"], group)
        inside = int((dev["width_ratio"] <= 1.0).sum())
        finite = dev["deviation_nm"][np.isfinite(dev["deviation_nm"])]
        out[group] = {"points": int(len(g)), "inside_ratio": round(inside / len(g), 4),
                      "within_1nm_ratio": round(float((dev["deviation_nm"] <= 1.0).mean()), 4),
                      "median_deviation_nm": round(float(finite.median()), 3) if len(finite) else None}
        inside_all += inside
        within_all += int((dev["deviation_nm"] <= 1.0).sum())
        n_all += len(g)
    out["all"] = {"points": n_all, "inside_ratio": round(inside_all / n_all, 4) if n_all else None,
                  "within_1nm_ratio": round(within_all / n_all, 4) if n_all else None}
    return out


def routes_to_geojson(routes: list[Route], frame: LocalFrame) -> dict:
    feats = []
    for r in routes:
        lat, lon = frame.to_latlon(r.xy[:, 0], r.xy[:, 1])
        feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[round(a, 5), round(b, 5)] for a, b in zip(lon, lat)]},
            "properties": {"route_id": r.route_id, "group": r.group, "group_name": GROUP_NAMES.get(r.group, r.group),
                           "course": round(r.course, 1), "width_nm": round(r.width_nm, 3),
                           "length_nm": round(r.length_nm(), 2), "n_points": r.n_points, "n_vessels": r.n_vessels},
        })
    return {"type": "FeatureCollection", "features": feats}


def load_model(path: Path | None = None) -> RouteModel:
    """저장된 GeoJSON에서 RouteModel을 복원한다 (Phase 4 탐지에서 사용)."""
    path = path or ARTIFACTS / "routes_noaa.geojson"
    gj = json.loads(path.read_text(encoding="utf-8"))
    frame = LocalFrame(**gj["frame"])
    routes = []
    for f in gj["features"]:
        p = f["properties"]
        lon, lat = np.array(f["geometry"]["coordinates"]).T
        x, y = frame.to_xy(lat, lon)
        routes.append(Route(p["route_id"], p["group"], int(p["route_id"].split("-")[1]), p["course"],
                            p["width_nm"], p["n_points"], p["n_vessels"], np.column_stack([x, y])))
    return RouteModel(routes, frame, CONFIG["routes"]["max_heading_diff_deg"])


def plot_routes(tracks: pd.DataFrame, routes: list[Route], frame: LocalFrame, path: Path, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    colors = {"C": "#4f8cff", "T": "#ff5a5f", "P": "#3ddc84", "G": "#ffb020", "F": "#c77dff", "X": "#9aa7bd"}
    fig, ax = plt.subplots(figsize=(12, 7.5), facecolor="#0b1424")
    ax.set_facecolor("#0b1424")
    bg = tracks.sample(min(len(tracks), 200_000), random_state=0)
    ax.scatter(bg["lon"], bg["lat"], s=0.2, c="#2a3a58", alpha=0.5, linewidths=0)
    for r in routes:
        lat, lon = frame.to_latlon(r.xy[:, 0], r.xy[:, 1])
        ax.plot(lon, lat, color=colors[r.group], lw=1.6, alpha=0.9)
        i = len(lon) // 2
        if len(lon) > 1:
            ax.annotate("", xy=(lon[min(i + 1, len(lon) - 1)], lat[min(i + 1, len(lon) - 1)]), xytext=(lon[i], lat[i]),
                        arrowprops={"arrowstyle": "->", "color": colors[r.group], "lw": 1.2})
    for g, c in colors.items():
        if any(r.group == g for r in routes):
            ax.plot([], [], color=c, lw=2, label=f"{GROUP_NAMES[g]} ({sum(r.group == g for r in routes)})")
    ax.legend(loc="lower left", facecolor="#111d33", labelcolor="#e6edf7", edgecolor="#2a3a58")
    ax.set_title(title, color="#e6edf7")
    ax.tick_params(colors="#8a9bb8")
    ax.set_aspect(1 / np.cos(np.radians(frame.lat0)))
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from ml.report import update_metrics, update_results_section

    t0 = time.time()
    cfg = CONFIG["routes"]
    frame = LocalFrame.from_bbox(CONFIG["noaa"]["bbox"])
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    points = prepare_points(tracks, cfg)
    days = sorted(points["ts"].dt.normalize().unique())

    # 1) 일반화 확인: 앞쪽 날짜로 학습 → 뒤쪽 날짜(holdout_days) 점이 차선 안에 드는 비율
    n_test = min(cfg.get("holdout_days", 1), len(days) - 1)
    train_days, test_days = days[:-n_test], days[-n_test:]
    day = points["ts"].dt.normalize()
    train, test = points[day.isin(train_days)], points[day.isin(test_days)]
    r_train, s_train = fit_routes(train, frame, cfg)
    holdout = evaluate_corridor(RouteModel(r_train, frame, cfg["max_heading_diff_deg"]), test)
    split_label = f"{len(train_days)}일 학습→{len(test_days)}일 검증"
    print(f"{split_label}: 항로 {len(r_train)}개, 검증 차선 포함률 {holdout['all']['inside_ratio']}")

    # 2) 최종 모델: 전체 기간으로 학습
    routes, s_all = fit_routes(points, frame, cfg)
    insample = evaluate_corridor(RouteModel(routes, frame, cfg["max_heading_diff_deg"]), points)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    gj = routes_to_geojson(routes, frame)
    gj["frame"] = {"lat0": frame.lat0, "lon0": frame.lon0}
    (ARTIFACTS / "routes_noaa.geojson").write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    plot_routes(tracks, routes, frame, ROOT / "docs" / "results" / "img" / "phase3_routes.png",
                f"학습된 정상 항로 {len(routes)}개 (NOAA {CONFIG['noaa']['region_name']})")

    stats = {
        "points_used": int(len(points)),
        "routes_total": len(routes),
        "per_group": s_all,
        "insample_corridor": insample,
        "holdout": {"train_days": [str(d.date()) for d in train_days], "test_days": [str(d.date()) for d in test_days],
                    "routes_trained": len(r_train), "per_group_train": s_train, "corridor": holdout},
        "elapsed_sec": round(time.time() - t0, 1),
    }
    update_metrics("phase3_routes", stats)

    rows = []
    for g in route_groups(cfg):
        s = s_all[g]
        if s.get("skipped"):
            rows.append(f"| {GROUP_NAMES[g]} | {s['points']:,} | 건너뜀(점 부족) | - | - | - | - |")
            continue
        h = holdout.get(g, {})
        i = insample.get(g, {})
        rows.append(f"| {GROUP_NAMES[g]} | {s['points']:,} | {s['clusters']} ({s['dropped_few_vessel_clusters']}) | {s['noise_ratio']:.1%} | "
                    f"{i.get('inside_ratio', 0):.1%} | {h.get('inside_ratio', 0):.1%} | {h.get('within_1nm_ratio', 0):.1%} |")
    md = f"""
## Phase 3 · 정상 항로 학습 (HDBSCAN)
측정: `python -m ml.routes` · 움직이는 점(SOG ≥ {cfg['min_sog_kn']}kn, {cfg['resample_sec']}초 간격) {len(points):,}개 · 처리 {stats['elapsed_sec']}초

| 선종 그룹 | 학습 점 수 | 항로 수 (선박 부족 제외 군집) | 노이즈 비율 | 차선 포함률(학습 데이터) | 차선 포함률({split_label}) | 1NM 이내({split_label}) |
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

- 전체 항로 {len(routes)}개, 차선 포함률(학습 데이터) {insample['all']['inside_ratio']:.1%}, {split_label} {holdout['all']['inside_ratio']:.1%} (1NM 이내 {holdout['all']['within_1nm_ratio']:.1%})
- 항로 인정 조건: 서로 다른 선박 {cfg['min_route_vessels']}척 이상이 지나간 군집
- 차선 포함률: 점이 같은 선종·같은 진행 방향(±{cfg['max_heading_diff_deg']}°) 항로의 차선 폭 안에 드는 비율
- 이미지: `docs/results/img/phase3_routes.png`
"""
    update_results_section("phase3_routes", md)
    print(f"완료: 항로 {len(routes)}개, 포함률 {insample['all']['inside_ratio']}, {stats['elapsed_sec']}초")


if __name__ == "__main__":
    main()
