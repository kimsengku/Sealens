"""재생 제어 API와 WebSocket."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .service import service

router = APIRouter()


class StartBody(BaseModel):
    speed: float | None = Field(None, gt=0, le=600)
    start_ts: str | None = None
    if_not_running: bool = False  # 화면 자동 시작용: 이미 재생 중이면 그대로 둠


@router.post("/replay/start")
async def replay_start(body: StartBody | None = None) -> dict:
    body = body or StartBody()
    if body.if_not_running and (service.running or service.loading):
        return service.status()
    try:
        await service.start(body.speed, body.start_ts)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"재생 시작 실패: {exc}") from exc
    return service.status()


@router.post("/replay/stop")
async def replay_stop() -> dict:
    await service.stop()
    return service.status()


class SpeedBody(BaseModel):
    speed: float = Field(..., gt=0, le=600)


@router.post("/replay/speed")
async def replay_speed(body: SpeedBody) -> dict:
    service.set_speed(body.speed)
    return service.status()


@router.get("/time")
def server_time() -> dict:
    """서버 시계 (WebSocket 지연 측정 시 클라이언트와의 시계 차이 보정용)."""
    import time
    return {"time": time.time()}


@router.get("/replay/status")
def replay_status() -> dict:
    return service.status()


@router.websocket("/ws")
async def ws(websocket: WebSocket):
    """메시지: snapshot(접속 직후) · positions(1초마다 변경 선박) · alert(새 경보) · status."""
    await websocket.accept()
    service.clients.add(websocket)
    try:
        await websocket.send_json(service.snapshot())
        while True:
            msg = await websocket.receive_text()
            if msg.startswith("ping:"):  # 지연 측정용 echo (클라이언트 시계로 왕복 시간 계산)
                await websocket.send_json({"type": "pong", "t": msg[5:]})
    except WebSocketDisconnect:
        pass
    finally:
        service.clients.discard(websocket)
