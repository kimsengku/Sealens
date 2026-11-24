"""항만·정박지 구역 자동 추출: 여러 선박이 멈춰 있던 격자 칸.

실행: python -m ml.anchorage → ml/artifacts/anchorages_noaa.json, metrics.json[phase4_anchorage]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
ARTIFACTS = ROOT / "ml" / "artifacts"


def build_zones(tracks: pd.DataFrame, bbox: dict, cfg: dict) -> set[tuple[int, int]]:
    stopped = tracks[tracks["sog"] <= cfg["stop_sog_kn"]]
    d = cfg["cell_deg"]
    ci = np.floor((stopped["lat"] - bbox["lat_min"]) / d).astype(int)
    cj = np.floor((stopped["lon"] - bbox["lon_min"]) / d).astype(int)
    counts = pd.DataFrame({"ci": ci, "cj": cj, "v": stopped["masked_id"]}).groupby(["ci", "cj"])["v"].nunique()
    core = {k for k, n in counts.items() if n >= cfg["min_vessels"]}
    zones = set()
    r = cfg["dilate_cells"]
    for i, j in core:
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                zones.add((i + di, j + dj))
    return zones


class AnchorageMap:
    def __init__(self, cells: set[tuple[int, int]], bbox: dict, cell_deg: float):
        self.cells, self.bbox, self.cell_deg = cells, bbox, cell_deg

    def contains(self, lat, lon) -> np.ndarray:
        lat, lon = np.atleast_1d(lat), np.atleast_1d(lon)
        ci = np.floor((lat - self.bbox["lat_min"]) / self.cell_deg).astype(int)
        cj = np.floor((lon - self.bbox["lon_min"]) / self.cell_deg).astype(int)
        return np.array([(a, b) in self.cells for a, b in zip(ci, cj)], dtype=bool)

    @classmethod
    def load(cls, path: Path | None = None) -> "AnchorageMap":
        data = json.loads((path or ARTIFACTS / "anchorages_noaa.json").read_text(encoding="utf-8"))
        return cls({tuple(c) for c in data["cells"]}, data["bbox"], data["cell_deg"])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from ml.report import update_metrics

    cfg, bbox = CONFIG["anchorage"], CONFIG["noaa"]["bbox"]
    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet",
                             columns=["masked_id", "lat", "lon", "sog"])
    zones = build_zones(tracks, bbox, cfg)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "anchorages_noaa.json").write_text(json.dumps(
        {"bbox": bbox, "cell_deg": cfg["cell_deg"], "cells": sorted([list(c) for c in zones])}), encoding="utf-8")
    amap = AnchorageMap(zones, bbox, cfg["cell_deg"])
    stopped = tracks[tracks["sog"] <= cfg["stop_sog_kn"]]
    share = float(amap.contains(stopped["lat"].to_numpy(), stopped["lon"].to_numpy()).mean())
    stats = {"zone_cells": len(zones), "stopped_points_inside_ratio": round(share, 4)}
    update_metrics("phase4_anchorage", stats)
    print(f"정박지 칸 {len(zones)}개, 멈춘 점 중 구역 안 비율 {share:.1%}")


if __name__ == "__main__":
    main()
