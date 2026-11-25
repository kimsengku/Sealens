"""서버 안에서 도는 실시간 재생 서비스: 1초마다 위치를 WebSocket으로, 탐지 주기마다 새 경보를 DB·WebSocket으로."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pandas as pd
from fastapi import WebSocket

from ..config import load_thresholds

ROOT = Path(os.getenv("SEALENS_ROOT", Path(__file__).resolve().parents[3]))
DATA = Path(os.getenv("SEALENS_DATA", ROOT / "data" / "processed"))
PG_DSN = os.getenv("SEALENS_PG_DSN", "postgresql://sealens:sealens@localhost:5432/sealens")


class LiveService:
    def __init__(self):
        self.cfg = load_thresholds()["live"]
        self.clients: set[WebSocket] = set()
        self.task: asyncio.Task | None = None
        self.engine = None
        self.replay = None
        self.speed = float(self.cfg["default_speed"])
        self.running = False
        self.loading = False
        self.alerts_sent: list[dict] = []
        self._resources = None
        self.error: str | None = None
        self.start_clock: pd.Timestamp | None = None
        self.push_min_risk = int(load_thresholds()["mobile"]["push_min_risk"])
        self.push_log: list[dict] = []

    # ---------- 자원 (첫 시작 때 한 번 읽음) ----------
    def _load(self):
        if self._resources is None:
            from ..rules import Context
            from ..scoring.scorer import RiskScorer
            tracks = pd.read_parquet(DATA / "noaa_tracks.parquet")
            vessels = pd.read_parquet(DATA / "noaa_vessels.parquet").drop(columns=["mmsi"])
            ctx = Context.load_default(ROOT)
            scorer = RiskScorer(ROOT, ctx, "cpu")
            self._resources = (tracks, vessels, ctx, scorer)
        return self._resources

    def _prepare(self, start: pd.Timestamp):
        from .engine import LiveEngine, Replay
        from .store import clear_source
        import psycopg
        tracks, vessels, ctx, scorer = self._load()
        self.replay = Replay(tracks, start)
        self.engine = LiveEngine(ctx, scorer, vessels, self.cfg)
        self.engine.feed(self.replay.history(self.cfg["buffer_hours"]), start)
        self.engine.take_changes()
        with psycopg.connect(PG_DSN) as conn, conn.cursor() as cur:
            clear_source(cur, "live")

    # ---------- 제어 ----------
    async def start(self, speed: float | None = None, start_ts: str | None = None):
        await self.stop()
        self.speed = float(speed or self.cfg["default_speed"])
        start = pd.Timestamp(start_ts or self.cfg["start_ts"])
        if start.tzinfo is None:
            start = start.tz_localize("UTC")
        self.loading, self.error = True, None
        try:
            await asyncio.get_running_loop().run_in_executor(None, self._prepare, start)
        except Exception as exc:  # noqa: BLE001
            self.loading, self.error = False, f"{type(exc).__name__}: {exc}"
            raise
        self.loading = False
        self.start_clock = start
        self.alerts_sent = []
        self.running = True
        self.task = asyncio.create_task(self._loop())
        await self.broadcast(self.snapshot())

    async def stop(self):
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self.task = None

    def set_speed(self, speed: float):
        self.speed = float(speed)

    # ---------- 루프 ----------
    async def _loop(self):
        loop = asyncio.get_running_loop()
        tick = float(self.cfg["tick_sec"])
        while self.running and not self.replay.finished:
            t0 = time.perf_counter()
            batch = self.replay.advance(tick * self.speed)
            clock = self.replay.clock
            self.engine.feed(batch, clock)
            changes = self.engine.take_changes()
            await self.broadcast({"type": "positions", "clock": clock.isoformat(), "sent_at": time.time(),
                                  "count": len(batch), "vessels": changes})
            if self.engine.due(clock):
                found = await loop.run_in_executor(None, self.engine.detect, clock)
                if found:
                    ids = await loop.run_in_executor(None, self._store, found)
                    from .engine import alert_message
                    for f, aid in zip(found, ids):
                        msg = alert_message(f["event"], f["alert"], aid)
                        msg["update"] = f["update"]
                        self.alerts_sent.append(msg)
                        await self.broadcast({"type": "alert", "clock": clock.isoformat(), "sent_at": time.time(),
                                              "alert": msg})
                        if msg["risk"] >= self.push_min_risk and not msg["update"]:
                            loop.run_in_executor(None, self._push, msg)  # 발송 결과를 기다리지 않음
                await self.broadcast({"type": "status", **self.status()})
            await asyncio.sleep(max(0.0, tick - (time.perf_counter() - t0)))
        self.running = False
        await self.broadcast({"type": "status", **self.status()})

    def _push(self, msg: dict) -> None:
        try:
            from ..push import alert_payload, send_all
            r = send_all(alert_payload(msg))
            self.push_log.append({"alert": msg["id"], **r})
        except Exception as exc:  # noqa: BLE001 - 푸시 실패가 재생을 멈추면 안 됨
            self.push_log.append({"alert": msg["id"], "error": f"{type(exc).__name__}: {exc}"})

    def _store(self, found: list[dict]) -> list[int]:
        import psycopg
        from .store import insert_event_alert
        ids = []
        with psycopg.connect(PG_DSN) as conn, conn.cursor() as cur:
            for f in found:
                ids.append(insert_event_alert(cur, f["event"], f["alert"], "live"))
        return ids

    # ---------- 상태·전송 ----------
    def status(self) -> dict:
        e = self.engine
        st = e.stats if e else None
        by_type: dict[str, int] = {}
        for a in self.alerts_sent:
            by_type[a["type"]] = by_type.get(a["type"], 0) + 1
        return {
            "running": self.running, "loading": self.loading, "error": self.error, "speed": self.speed,
            "clock": self.replay.clock.isoformat() if self.replay else None,
            "start_clock": self.start_clock.isoformat() if self.start_clock is not None else None,
            "active_vessels": e.active_vessels(self.replay.clock) if e else 0,
            "tracked_vessels": len(e.latest) if e else 0,
            "messages": st.messages if st else 0, "alerts": len(self.alerts_sent),
            "alerts_by_type": by_type,
            "detect_runs": st.detect_runs if st else 0,
            "last_detect_sec": round(st.detect_sec[-1], 3) if st and st.detect_sec else None,
            "clients": len(self.clients),
            "push_log": self.push_log[-5:],
        }

    def snapshot(self) -> dict:
        return {"type": "snapshot", "status": self.status(), "sent_at": time.time(),
                "vessels": list(self.engine.latest.values()) if self.engine else [],
                "alerts": sorted(self.alerts_sent, key=lambda a: -a["risk"])[:50]}

    async def broadcast(self, msg: dict):
        if not self.clients:
            return
        text = json.dumps(msg, ensure_ascii=False, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


service = LiveService()
