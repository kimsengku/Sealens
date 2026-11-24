-- Phase 4: 이벤트 테이블 확장 (여러 번 실행해도 안전)
ALTER TABLE events ALTER COLUMN vessel_ids DROP NOT NULL;
ALTER TABLE events ADD COLUMN IF NOT EXISTS masked_ids TEXT[];
ALTER TABLE events ADD COLUMN IF NOT EXISTS score SMALLINT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS reasons TEXT[];
ALTER TABLE events ADD COLUMN IF NOT EXISTS source TEXT;
CREATE INDEX IF NOT EXISTS events_type_start ON events (type, start_ts);
CREATE INDEX IF NOT EXISTS events_geom ON events USING GIST (geom);
