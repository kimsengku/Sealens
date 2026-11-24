"""WebSocket 종단 간 실측: 서버(docker) 재생 시작 → 메시지 수신 → 전달 지연·처리량 기록.

실행(저장소 루트, docker compose 실행 중): python -m backend.app.live.ws_check --seconds 180 --speed 8
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
API = "http://localhost:8000"


def post(path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def clock_offset(n: int = 20) -> tuple[float, float]:
    """서버 시계 - 클라이언트 시계 (초). 왕복 시간이 가장 짧은 측정값 사용 (NTP 방식)."""
    best = None
    for _ in range(n):
        t0 = time.time()
        srv = json.loads(urllib.request.urlopen(API + "/time").read())["time"]
        t1 = time.time()
        rtt = t1 - t0
        if best is None or rtt < best[1]:
            best = (srv - (t0 + t1) / 2, rtt)
    return best


async def run(seconds: float, speed: float) -> dict:
    offset, rtt = clock_offset()
    import websockets
    lat_pos, lat_alert, msgs, vessels_per_msg, alerts, kinds = [], [], 0, [], [], {}
    first_pos = None
    async with websockets.connect("ws://localhost:8000/ws", max_size=2 ** 24) as ws:
        await ws.recv()  # snapshot
        t_req = time.time()
        start = await asyncio.get_running_loop().run_in_executor(None, post, "/replay/start", {"speed": speed})
        t_ready = time.time()
        t_end = time.time() + seconds
        rtts = []

        async def pinger():
            while time.time() < t_end:
                await ws.send(f"ping:{time.perf_counter()}")
                await asyncio.sleep(1.0)

        ping_task = asyncio.create_task(pinger())
        while time.time() < t_end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=5)
            except asyncio.TimeoutError:
                continue
            now = time.time()
            m = json.loads(raw)
            kinds[m["type"]] = kinds.get(m["type"], 0) + 1
            if m["type"] == "pong":
                rtts.append((time.perf_counter() - float(m["t"])) * 1000)
            elif m["type"] == "positions":
                msgs += 1
                first_pos = first_pos or now
                lat_pos.append((now + offset - m["sent_at"]) * 1000)
                vessels_per_msg.append(len(m["vessels"]))
            elif m["type"] == "alert":
                lat_alert.append((now + offset - m["sent_at"]) * 1000)
                alerts.append(m["alert"])
        ping_task.cancel()
    status = json.loads(urllib.request.urlopen(API + "/replay/status").read().decode("utf-8"))
    post("/replay/stop")
    lp = np.array(lat_pos) if lat_pos else np.zeros(1)
    return {
        "speed": speed, "seconds": seconds, "clock_offset_ms": round(offset * 1000, 1), "offset_rtt_ms": round(rtt * 1000, 2), "start_request_to_ready_sec": round(t_ready - t_req, 2),
        "start_status": {k: start.get(k) for k in ("clock", "tracked_vessels")},
        "message_types": kinds, "positions_msgs_per_sec": round(msgs / seconds, 2),
        "vessels_per_positions_msg_mean": round(float(np.mean(vessels_per_msg)), 1) if vessels_per_msg else 0,
        "ws_rtt_ms_median": round(float(np.median(rtts)), 2), "ws_rtt_ms_p95": round(float(np.quantile(rtts, 0.95)), 2),
        "ws_rtt_ms_max": round(float(np.max(rtts)), 2), "ws_one_way_ms_median_est": round(float(np.median(rtts)) / 2, 2),
        "ping_count": len(rtts),
        "note": "지연 = 클라이언트 시계 기준 WebSocket 왕복(ping→pong)/2. 서버(Docker VM)와 클라이언트 시계는 측정 중 수백 ms 이상 어긋나 sent_at 비교는 사용하지 않음",
        "alerts_received": len(alerts), "alert_examples": [(a["type_name"], a["vessels"], a["risk"]) for a in
                                                           sorted(alerts, key=lambda a: -a["risk"])[:5]],
        "server_status_end": {k: status.get(k) for k in ("clock", "active_vessels", "messages", "alerts",
                                                         "detect_runs", "last_detect_sec")},
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=180)
    ap.add_argument("--speed", type=float, default=8)
    args = ap.parse_args()
    from ml.report import update_metrics
    r = asyncio.run(run(args.seconds, args.speed))
    update_metrics("phase7_ws_e2e", r)
    print(json.dumps(r, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
