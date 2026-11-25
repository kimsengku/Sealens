"""Web Push: VAPID 키(처음 실행 시 생성, git 제외) · 구독 저장 · 고위험 경보 발송."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .config import load_thresholds
from .db import engine

router = APIRouter()
SECRETS = Path(os.getenv("SEALENS_SECRETS", Path(__file__).resolve().parents[2] / "secrets"))
KEY_PEM = SECRETS / "vapid_private.pem"


def _ensure_keys() -> str:
    """VAPID 키가 없으면 만들고, 브라우저 구독에 쓰는 공개키(base64url)를 돌려준다."""
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid01

    if not KEY_PEM.exists():
        SECRETS.mkdir(parents=True, exist_ok=True)
        v = Vapid01()
        v.generate_keys()
        v.save_key(str(KEY_PEM))
    v = Vapid01.from_file(str(KEY_PEM))
    raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


@router.get("/push/public-key")
def public_key() -> dict:
    return {"key": _ensure_keys()}


class Subscription(BaseModel):
    endpoint: str
    keys: dict
    expirationTime: float | None = None


@router.post("/push/subscribe")
def subscribe(sub: Subscription) -> dict:
    with engine.begin() as c:
        c.execute(text("""INSERT INTO push_subscriptions (endpoint, data) VALUES (:e, CAST(:d AS JSONB))
                          ON CONFLICT (endpoint) DO UPDATE SET data = EXCLUDED.data"""),
                  {"e": sub.endpoint, "d": json.dumps(sub.model_dump())})
        n = c.execute(text("SELECT count(*) FROM push_subscriptions")).scalar()
    return {"ok": True, "subscriptions": n}


class Unsubscribe(BaseModel):
    endpoint: str


@router.post("/push/unsubscribe")
def unsubscribe(body: Unsubscribe) -> dict:
    with engine.begin() as c:
        c.execute(text("DELETE FROM push_subscriptions WHERE endpoint = :e"), {"e": body.endpoint})
    return {"ok": True}


def send_all(payload: dict) -> dict:
    """모든 구독에 발송. 만료된 구독(404·410)은 지운다. 결과 건수를 돌려준다."""
    from pywebpush import WebPushException, webpush

    _ensure_keys()
    subject = load_thresholds()["mobile"]["push_subject"]
    with engine.connect() as c:
        subs = c.execute(text("SELECT endpoint, data FROM push_subscriptions")).fetchall()
    sent, failed, removed = 0, 0, []
    for endpoint, data in subs:
        try:
            webpush(subscription_info=data, data=json.dumps(payload, ensure_ascii=False),
                    vapid_private_key=str(KEY_PEM), vapid_claims={"sub": subject}, ttl=600)
            sent += 1
        except WebPushException as exc:
            failed += 1
            if exc.response is not None and exc.response.status_code in (404, 410):
                removed.append(endpoint)
        except Exception:  # noqa: BLE001 - 네트워크 오류 등은 실패로만 집계
            failed += 1
    if removed:
        with engine.begin() as c:
            c.execute(text("DELETE FROM push_subscriptions WHERE endpoint = ANY(:e)"), {"e": removed})
    return {"subscriptions": len(subs), "sent": sent, "failed": failed, "removed": len(removed)}


def alert_payload(msg: dict) -> dict:
    vessels = " ↔ ".join(msg["vessels"])
    return {"title": f"[위험도 {msg['risk']}] {msg['type_name']}", "body": f"선박 {vessels} · " + msg["summary"][:120],
            "url": f"/alerts/{msg['id']}", "tag": f"alert-{msg['id']}", "risk": msg["risk"]}


@router.post("/push/test")
def push_test() -> dict:
    """가장 위험한 경보로 시험 발송 (설정 화면의 '테스트 알림')."""
    with engine.connect() as c:
        r = c.execute(text("""SELECT a.id, e.type, e.masked_ids, a.risk, a.summary FROM alerts a JOIN events e ON e.id = a.event_id
                              ORDER BY (a.source = 'live') DESC, a.risk DESC LIMIT 1""")).fetchone()
    if r is None:
        raise HTTPException(404, "보낼 경보가 없습니다")
    from .api import TYPE_NAMES
    msg = {"id": r.id, "type_name": TYPE_NAMES[r.type], "vessels": list(r.masked_ids), "risk": r.risk, "summary": r.summary}
    return send_all({**alert_payload(msg), "title": "[테스트] " + alert_payload(msg)["title"]})
