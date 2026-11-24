from pathlib import Path

import yaml

THRESHOLDS_PATH = Path(__file__).with_name("thresholds.yaml")


def load_thresholds() -> dict:
    with THRESHOLDS_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
