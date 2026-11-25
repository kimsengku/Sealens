"""SeaLens 전체 점검: 서비스 상태 → 테스트 → 화면 빌드 → API·화면·WebSocket 응답 → 실측값 확인.

실행(저장소 루트, docker compose 실행 중): .venv\\Scripts\\python scripts\\verify.py [--skip-build]
결과는 화면 표와 docs/results/metrics.json[phase11_verify]에 기록.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
API = "http://localhost:8000"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'✅' if ok else '❌'} {name}  {detail}", flush=True)


def run(cmd: list[str] | str, cwd: Path = ROOT, timeout: int = 900) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, shell=isinstance(cmd, str))
    return p.returncode, (p.stdout + p.stderr).strip()


def last_line(s: str) -> str:
    lines = [x for x in s.splitlines() if x.strip()]
    return lines[-1][:140] if lines else ""


def http(url: str, timeout: float = 15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body = r.read()
        return r.status, body


async def ws_snapshot() -> dict:
    import websockets
    async with websockets.connect("ws://localhost:8000/ws", max_size=2 ** 24) as ws:
        m = json.loads(await asyncio.wait_for(ws.recv(), 10))
        await ws.send("ping:1")
        while True:
            x = json.loads(await asyncio.wait_for(ws.recv(), 10))
            if x.get("type") == "pong":
                return m


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true", help="프론트엔드 빌드 생략")
    args = ap.parse_args()
    t0 = time.time()

    # 1) 서비스
    code, out = run(["docker", "compose", "ps", "--format", "{{.Service}} {{.State}}"])
    running = {l.split()[0] for l in out.splitlines() if l.endswith("running")}
    need = {"db", "backend", "frontend", "mobile-pwa"}
    check("Docker 서비스 4개 실행", need <= running, ", ".join(sorted(running)))

    # 2) 테스트
    code, out = run(["docker", "compose", "exec", "-T", "-e", "SEALENS_REQUIRE_DB=1", "backend", "pytest", "-q"])
    check("백엔드 테스트 (Docker, DB 포함)", code == 0, last_line(out))
    code, out = run([str(PY), "-m", "pytest", "-q", "ml/tests"])
    check("ML 테스트", code == 0, last_line(out))

    # 3) 화면 빌드
    if not args.skip_build:
        for app in ("frontend", "mobile-pwa"):
            code, out = run("npm run build", cwd=ROOT / app)
            check(f"{app} 빌드", code == 0, "built" if code == 0 else last_line(out))

    # 4) API·화면
    try:
        s, b = http(f"{API}/health")
        h = json.loads(b)
        check("API /health · DB·PostGIS", h["status"] == "ok", str(h["db"].get("postgis", ""))[:20])
    except Exception as e:  # noqa: BLE001
        check("API /health · DB·PostGIS", False, str(e))
    for path, key in [("/alerts?limit=1", None), ("/alerts/search?limit=1", "total"), ("/stats/summary", "model"),
                      ("/stats/live", "hourly"), ("/stats/overview", "detection"), ("/map/config", "routes"),
                      ("/mobile/alerts?limit=1", "alerts"), ("/push/public-key", "key"), ("/replay/status", "running"),
                      ("/config/thresholds", "dark_activity")]:
        try:
            s, b = http(API + path)
            j = json.loads(b)
            check(f"API {path.split('?')[0]}", s == 200 and (key is None or key in j), f"{len(b):,} bytes")
        except Exception as e:  # noqa: BLE001
            check(f"API {path.split('?')[0]}", False, str(e))
    for url in ("http://localhost:5173/", "http://localhost:5173/history", "http://localhost:5174/",
                "http://localhost:5174/manifest.webmanifest", "http://localhost:5174/sw.js", "http://localhost:5173/land.geojson"):
        try:
            s, b = http(url)
            check(f"화면 {url.replace('http://localhost:', ':')}", s == 200, f"{len(b):,} bytes")
        except Exception as e:  # noqa: BLE001
            check(f"화면 {url}", False, str(e))
    try:
        snap = asyncio.run(ws_snapshot())
        check("WebSocket /ws (snapshot + ping/pong)", snap.get("type") == "snapshot",
              f"재생 {'중' if snap['status']['running'] else '정지'} · 선박 {len(snap['vessels'])}척")
    except Exception as e:  # noqa: BLE001
        check("WebSocket /ws", False, str(e))

    # 5) 실측값 (추측 금지 원칙: 스크립트로 측정된 값이 있는지)
    m = json.loads((ROOT / "docs" / "results" / "metrics.json").read_text(encoding="utf-8"))
    f1 = m.get("phase5_evaluation", {}).get("detection", {}).get("hybrid_gbm(supervised)", {}).get("f1")
    check("결합 모델 F1 ≥ 0.85 (metrics.json)", bool(f1 and f1 >= 0.85), f"F1 {f1}")
    for k in ("phase2_noaa", "phase3_routes", "phase3_coverage", "phase4_rules", "phase5_evaluation", "phase6_risk",
              "phase7_replay_bench", "phase7_ws_e2e"):
        check(f"실측 기록 {k}", k in m and "measured_at" in m[k], m.get(k, {}).get("measured_at", "없음"))

    passed = sum(ok for _, ok, _ in results)
    summary = {"passed": passed, "total": len(results), "failed": [n for n, ok, _ in results if not ok],
               "elapsed_sec": round(time.time() - t0, 1)}
    sys.path.insert(0, str(ROOT))
    from ml.report import update_metrics
    update_metrics("phase11_verify", summary)
    print(f"\n결과: {passed}/{len(results)} 통과 · {summary['elapsed_sec']}초")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
