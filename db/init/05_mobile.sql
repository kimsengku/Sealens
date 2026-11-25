-- Phase 10: Web Push 구독, 모바일 조치 상태 (여러 번 실행해도 안전)
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id          SERIAL PRIMARY KEY,
    endpoint    TEXT UNIQUE NOT NULL,
    data        JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_status_check;
ALTER TABLE alerts ADD CONSTRAINT alerts_status_check
    CHECK (status IN ('new', 'ack', 'false_positive', 'tracking', 'shared', 'dispatched', 'vhf'));
