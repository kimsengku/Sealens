"""실측값 기록 도우미: metrics.json 병합 + RESULTS.md 구간 교체."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METRICS = ROOT / "docs" / "results" / "metrics.json"
RESULTS = ROOT / "docs" / "results" / "RESULTS.md"


def update_metrics(key: str, value: dict) -> None:
    text = METRICS.read_text(encoding="utf-8").strip() if METRICS.exists() else ""
    data = json.loads(text) if text else {}
    value = {**value, "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    data[key] = value
    METRICS.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=_jsonable) + "\n", encoding="utf-8")


def update_results_section(key: str, markdown: str) -> None:
    start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
    text = RESULTS.read_text(encoding="utf-8") if RESULTS.exists() else "# 실측 결과\n"
    block = f"{start}\n{markdown.strip()}\n{end}"
    if start in text and end in text:
        before = text.split(start)[0]
        after = text.split(end, 1)[1]
        text = before + block + after
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    RESULTS.write_text(text, encoding="utf-8")


def _jsonable(o):
    """numpy 값·배열을 JSON으로 바꾼다."""
    if hasattr(o, "tolist"):
        return o.tolist()
    if hasattr(o, "item"):
        return o.item()
    return str(o)
