"""탐지 규칙 공통: 컨텍스트(학습된 항로·커버리지·정박지)와 이벤트 형식."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EVENT_TYPES = ("dark", "rendezvous", "deviation", "loitering", "static_mismatch")
EVENT_NAMES = {"dark": "AIS 신호 소실", "rendezvous": "선박 간 접선 의심", "deviation": "정상 항로 이탈",
               "loitering": "장시간 배회", "static_mismatch": "정적정보 불일치"}
EARTH_RADIUS_NM = 3440.065


@dataclass
class Context:
    """탐지에 필요한 학습 결과. 없는 항목은 해당 조건을 건너뛴다(테스트·다른 해역 대비)."""
    bbox: dict
    route_model: Any = None      # ml.routes.RouteModel
    coverage: Any = None         # ml.coverage.CoverageMap
    anchorage: Any = None        # ml.anchorage.AnchorageMap
    predictor: Any = None        # ml.models.traj_lstm.Predictor (없으면 등속 예측)

    def in_anchorage(self, lat, lon) -> np.ndarray:
        if self.anchorage is None:
            return np.zeros(len(np.atleast_1d(lat)), dtype=bool)
        return self.anchorage.contains(np.asarray(lat), np.asarray(lon))

    def coverage_status(self, lat, lon) -> np.ndarray:
        if self.coverage is None:
            return np.full(len(np.atleast_1d(lat)), "unknown", dtype=object)
        return self.coverage.status(np.asarray(lat), np.asarray(lon))

    def edge_distance_nm(self, lat, lon) -> np.ndarray:
        lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
        b = self.bbox
        k = 60.0 * np.cos(np.radians((b["lat_min"] + b["lat_max"]) / 2))
        return np.minimum.reduce([(lat - b["lat_min"]) * 60, (b["lat_max"] - lat) * 60,
                                  (lon - b["lon_min"]) * k, (b["lon_max"] - lon) * k])

    @classmethod
    def load_default(cls, root: Path | None = None, source: str = "noaa", with_predictor: bool = True) -> "Context":
        """ml/artifacts의 학습 결과를 읽는다 (저장소 루트가 import 경로에 있어야 함)."""
        import yaml

        from ml.anchorage import AnchorageMap
        from ml.coverage import CoverageMap
        from ml.routes import load_model

        root = root or Path(__file__).resolve().parents[3]
        cfg = yaml.safe_load((root / "ml" / "config.yaml").read_text(encoding="utf-8"))
        art = root / "ml" / "artifacts"
        predictor = None
        model_path = art / "models" / "traj_lstm.pt"
        if with_predictor and model_path.exists():
            try:
                from ml.models.traj_lstm import Predictor
                predictor = Predictor(model_path)
            except ImportError:  # torch 미설치 환경 → 등속 예측
                predictor = None
        return cls(bbox=cfg[source]["bbox"],
                   route_model=load_model(art / f"routes_{source}.geojson"),
                   coverage=CoverageMap.load(art / f"coverage_{source}.geojson"),
                   anchorage=AnchorageMap.load(art / f"anchorages_{source}.json"),
                   predictor=predictor)


@dataclass
class Event:
    type: str
    vessels: list[str]
    start_ts: pd.Timestamp
    end_ts: pd.Timestamp
    lat: float
    lon: float
    score: int
    reasons: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"type": self.type, "type_name": EVENT_NAMES[self.type], "vessels": self.vessels,
                "start_ts": self.start_ts, "end_ts": self.end_ts,
                "duration_min": round((self.end_ts - self.start_ts).total_seconds() / 60, 1),
                "lat": float(self.lat), "lon": float(self.lon), "score": int(self.score),
                "reasons": self.reasons, "details": self.details}


def to_frame(events: list[Event]) -> pd.DataFrame:
    cols = ["type", "type_name", "vessels", "start_ts", "end_ts", "duration_min", "lat", "lon", "score",
            "reasons", "details"]
    return pd.DataFrame([e.as_dict() for e in events], columns=cols)


def clamp_score(x: float) -> int:
    return int(max(0, min(100, round(x))))


def haversine_nm(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_NM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def dead_reckon(lat, lon, sog_kn, cog_deg, hours):
    """등속·등침로 가정 예측 위치 (Phase 5에서 LSTM 예측으로 교체)."""
    dist = sog_kn * hours
    lat2 = lat + dist * np.cos(np.radians(cog_deg)) / 60.0
    lon2 = lon + dist * np.sin(np.radians(cog_deg)) / (60.0 * np.cos(np.radians(lat)))
    return lat2, lon2


def bearing_deg(lat1, lon1, lat2, lon2):
    dy = (lat2 - lat1) * 60.0
    dx = (lon2 - lon1) * 60.0 * np.cos(np.radians(lat1))
    return (np.degrees(np.arctan2(dx, dy)) + 360.0) % 360.0


def prefix(masked_id: pd.Series) -> pd.Series:
    return masked_id.str[0]
