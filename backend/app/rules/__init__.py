"""이상행위 탐지 규칙 5종. 입력은 정제·마스킹된 항적(ml.data.ingest 결과 형식)."""
from __future__ import annotations

import pandas as pd

from ..config import load_thresholds
from . import dark, deviation, loitering, rendezvous, static
from .common import EVENT_NAMES, EVENT_TYPES, Context, Event, to_frame

DETECTORS = {
    "dark": (dark.detect, "dark_activity"),
    "rendezvous": (rendezvous.detect, "rendezvous"),
    "deviation": (deviation.detect, "deviation"),
    "loitering": (loitering.detect, "loitering"),
    "static_mismatch": (static.detect, "static_mismatch"),
}


def detect_all(tracks: pd.DataFrame, ctx: Context, thresholds: dict | None = None,
               only: list[str] | None = None) -> pd.DataFrame:
    th = thresholds or load_thresholds()
    events: list[Event] = []
    for name, (fn, key) in DETECTORS.items():
        if only and name not in only:
            continue
        events.extend(fn(tracks, ctx, th[key]))
    return to_frame(events)


__all__ = ["Context", "Event", "EVENT_NAMES", "EVENT_TYPES", "detect_all", "DETECTORS"]
