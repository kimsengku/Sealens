"""실시간(재생) 엔진: 재생 시계 → 메시지 배치 → 선박 최신 상태·탐지 버퍼 → 주기적 탐지·위험도.

서버(asyncio)와 벤치마크(CLI) 양쪽에서 같은 코드를 쓴다. I/O(DB·WebSocket)는 호출하는 쪽이 담당.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..rules import Context, detect_all
from ..rules.common import EVENT_NAMES


class Replay:
    """시간순으로 정렬된 항적을 시뮬레이션 시계에 맞춰 잘라 준다."""

    def __init__(self, tracks: pd.DataFrame, start: pd.Timestamp):
        self.tracks = tracks.sort_values("ts", kind="stable").reset_index(drop=True)
        self.clock = start
        self._pos = int(self.tracks["ts"].searchsorted(start, side="right"))
        self.end = self.tracks["ts"].iloc[-1]

    def history(self, hours: float) -> pd.DataFrame:
        lo = self.clock - pd.Timedelta(hours=hours)
        return self.tracks[(self.tracks["ts"] > lo) & (self.tracks["ts"] <= self.clock)]

    def advance(self, sim_seconds: float) -> pd.DataFrame:
        new_clock = self.clock + pd.Timedelta(seconds=sim_seconds)
        hi = int(self.tracks["ts"].searchsorted(new_clock, side="right"))
        batch = self.tracks.iloc[self._pos:hi]
        self._pos, self.clock = hi, new_clock
        return batch

    @property
    def finished(self) -> bool:
        return self.clock >= self.end


@dataclass
class LiveStats:
    messages: int = 0
    ingest_sec: float = 0.0
    detect_runs: int = 0
    detect_sec: list = field(default_factory=list)
    score_sec: list = field(default_factory=list)
    alerts: int = 0
    alert_lag_sim_min: list = field(default_factory=list)   # 이벤트 종료(탐지 가능 시점) → 경보까지 시뮬레이션 지연


class LiveEngine:
    def __init__(self, ctx: Context, scorer, vessels: pd.DataFrame, cfg: dict):
        self.ctx, self.scorer, self.vessels, self.cfg = ctx, scorer, vessels, cfg
        self.buffer = pd.DataFrame()
        self.latest: dict[str, dict] = {}
        self.changed: set[str] = set()
        self.sent: dict[tuple, int] = {}          # 이벤트 키 → 보낸 위험도
        self.rule_seen: dict[tuple, int] = {}     # 이벤트 키 → 마지막으로 평가한 규칙 점수
        self.events_seen = pd.DataFrame()
        self.last_detect: pd.Timestamp | None = None
        self.stats = LiveStats()

    # ---------- 입력 ----------
    def feed(self, batch: pd.DataFrame, clock: pd.Timestamp) -> None:
        if batch.empty:
            return
        t = time.perf_counter()
        self.buffer = pd.concat([self.buffer, batch], ignore_index=True) if len(self.buffer) else batch.copy()
        last = batch.drop_duplicates("masked_id", keep="last")
        for r in last.itertuples(index=False):
            self.latest[r.masked_id] = {"id": r.masked_id, "lat": round(float(r.lat), 5), "lon": round(float(r.lon), 5),
                                        "sog": None if pd.isna(r.sog) else round(float(r.sog), 1),
                                        "cog": None if pd.isna(r.cog) else round(float(r.cog), 0),
                                        "ts": r.ts.isoformat(), "group": r.masked_id[0]}
            self.changed.add(r.masked_id)
        self.stats.messages += len(batch)
        self.stats.ingest_sec += time.perf_counter() - t

    def take_changes(self) -> list[dict]:
        out = [self.latest[v] for v in self.changed]
        self.changed.clear()
        return out

    def active_vessels(self, clock: pd.Timestamp, within_min: float = 30) -> int:
        lo = (clock - pd.Timedelta(minutes=within_min)).isoformat()
        return sum(1 for v in self.latest.values() if v["ts"] >= lo)

    # ---------- 탐지 ----------
    def due(self, clock: pd.Timestamp) -> bool:
        return self.last_detect is None or clock - self.last_detect >= pd.Timedelta(minutes=self.cfg["detect_every_min"])

    def detect(self, clock: pd.Timestamp) -> list[dict]:
        """버퍼에 규칙 5종 → 새 이벤트(또는 위험도가 크게 오른 이벤트)에 위험도·SHAP·요약."""
        t0 = time.perf_counter()
        self.last_detect = clock
        lo = clock - pd.Timedelta(hours=self.cfg["buffer_hours"])
        self.buffer = self.buffer[self.buffer["ts"] > lo]
        if self.buffer.empty:
            return []
        events = detect_all(self.buffer, self.ctx)
        self.stats.detect_runs += 1
        self.stats.detect_sec.append(time.perf_counter() - t0)
        if events.empty:
            return []
        # 정적정보 불일치는 버퍼 전체 기간 이벤트라 시작 시각이 매번 바뀜 → 선박 단위로만 구분
        events["key"] = [(e.type, tuple(e.vessels), "" if e.type == "static_mismatch" else e.start_ts.floor("30min"))
                         for e in events.itertuples()]
        # 진행 중(버퍼 끝에 걸친) 배회·접선은 다음 주기에 다시 평가
        self.events_seen = pd.concat([self.events_seen, events], ignore_index=True).drop_duplicates("key", keep="last")
        tracks_by_vessel = {v: g for v, g in self.buffer.groupby("masked_id")}
        ex = self.events_seen.explode("vessels")
        events_by_vessel = {v: g for v, g in ex.groupby("vessels")}
        out = []
        for ev in events.to_dict("records"):
            key = ev["key"]
            if self.rule_seen.get(key) == ev["score"]:   # 규칙 점수가 그대로면 재평가 생략
                continue
            self.rule_seen[key] = ev["score"]
            ts = time.perf_counter()
            a = self.scorer.build_alert(ev, self.buffer, tracks_by_vessel, events_by_vessel, self.vessels, self.events_seen)
            self.stats.score_sec.append(time.perf_counter() - ts)
            prev = self.sent.get(key)
            if a["risk"] < self.cfg["min_alert_risk"]:
                continue
            if prev is not None and a["risk"] < prev + self.cfg["rescore_risk_delta"]:
                continue
            self.sent[key] = a["risk"]
            self.stats.alerts += 1
            self.stats.alert_lag_sim_min.append((clock - ev["end_ts"]).total_seconds() / 60)
            out.append({"event": ev, "alert": a, "update": prev is not None})
        return out


def alert_message(ev: dict, a: dict, alert_id: int | None) -> dict:
    """WebSocket·모바일 알림용 요약 (상세는 GET /alerts/{id})."""
    return {"id": alert_id, "type": ev["type"], "type_name": EVENT_NAMES[ev["type"]], "vessels": list(ev["vessels"]),
            "risk": a["risk"], "level": a["level"], "alert": a["alert"], "start_ts": ev["start_ts"].isoformat(),
            "end_ts": ev["end_ts"].isoformat(), "lat": ev["lat"], "lon": ev["lon"], "reasons": list(ev["reasons"]),
            "summary": a["summary"]}
