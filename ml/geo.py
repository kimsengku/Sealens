"""해역 단위 평면 좌표(해리, NM)와 거리 계산.

좁은 해역(수백 km)이라 등장방형 근사(equirectangular)를 쓴다. 해역 중심 위도에서 경도 1도 = 60·cos(lat0) NM.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LocalFrame:
    lat0: float
    lon0: float

    @classmethod
    def from_bbox(cls, bbox: dict) -> "LocalFrame":
        return cls((bbox["lat_min"] + bbox["lat_max"]) / 2, (bbox["lon_min"] + bbox["lon_max"]) / 2)

    def to_xy(self, lat, lon):
        lat = np.asarray(lat, dtype="float64")
        lon = np.asarray(lon, dtype="float64")
        x = (lon - self.lon0) * 60.0 * np.cos(np.radians(self.lat0))
        y = (lat - self.lat0) * 60.0
        return x, y

    def to_latlon(self, x, y):
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        lat = y / 60.0 + self.lat0
        lon = x / (60.0 * np.cos(np.radians(self.lat0))) + self.lon0
        return lat, lon


def point_to_polyline(px, py, line_xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """점들에서 폴리라인까지의 최소 거리(NM)와, 가장 가까운 선분의 진행 방위(도, 북=0 시계방향).

    px, py: (N,) / line_xy: (M, 2), M >= 2
    """
    px = np.asarray(px, dtype="float64")[:, None]
    py = np.asarray(py, dtype="float64")[:, None]
    a = line_xy[:-1]
    b = line_xy[1:]
    ab = b - a
    ab_len2 = np.maximum((ab ** 2).sum(axis=1), 1e-12)
    t = ((px - a[:, 0]) * ab[:, 0] + (py - a[:, 1]) * ab[:, 1]) / ab_len2
    t = np.clip(t, 0.0, 1.0)
    cx = a[:, 0] + t * ab[:, 0]
    cy = a[:, 1] + t * ab[:, 1]
    d = np.hypot(px - cx, py - cy)
    idx = d.argmin(axis=1)
    seg = ab[idx]
    bearing = (np.degrees(np.arctan2(seg[:, 0], seg[:, 1])) + 360.0) % 360.0
    return d[np.arange(len(idx)), idx], bearing


def angle_diff(a, b):
    """두 방위의 차이(0~180도)."""
    d = np.abs((np.asarray(a) - np.asarray(b) + 180.0) % 360.0 - 180.0)
    return d
