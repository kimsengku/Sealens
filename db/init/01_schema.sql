-- SeaLens 초기 스키마 (Phase 1). docs/ARCHITECTURE.md 데이터 모델과 일치시킨다.
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS vessels (
    id            SERIAL PRIMARY KEY,
    masked_id     TEXT UNIQUE NOT NULL,          -- 화면 표시용 가상 ID (예: C-0217)
    mmsi_hash     TEXT UNIQUE NOT NULL,          -- 원본 MMSI 해시
    vessel_type   INTEGER,
    length_m      REAL,
    width_m       REAL,
    flag_mid      TEXT,                          -- MMSI 앞 3자리(MID) 기반 국적
    source        TEXT NOT NULL                  -- noaa / mof
);

CREATE TABLE IF NOT EXISTS positions (
    id         BIGSERIAL PRIMARY KEY,
    vessel_id  INTEGER NOT NULL REFERENCES vessels(id),
    ts         TIMESTAMPTZ NOT NULL,
    geom       GEOGRAPHY(Point, 4326) NOT NULL,
    sog        REAL,
    cog        REAL,
    heading    REAL
);
CREATE INDEX IF NOT EXISTS positions_vessel_ts ON positions (vessel_id, ts);
CREATE INDEX IF NOT EXISTS positions_geom ON positions USING GIST (geom);

CREATE TABLE IF NOT EXISTS routes (
    id           SERIAL PRIMARY KEY,
    vessel_type  INTEGER,
    cluster_id   INTEGER NOT NULL,
    centerline   GEOGRAPHY(LineString, 4326) NOT NULL,
    width_nm     REAL
);

CREATE TABLE IF NOT EXISTS coverage_cells (
    id               SERIAL PRIMARY KEY,
    cell             GEOGRAPHY(Polygon, 4326) NOT NULL,
    mean_gap_sec     REAL,
    good_reception   BOOLEAN
);

CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    type        TEXT NOT NULL CHECK (type IN ('dark','rendezvous','deviation','loitering','static_mismatch')),
    vessel_ids  INTEGER[] NOT NULL,
    start_ts    TIMESTAMPTZ NOT NULL,
    end_ts      TIMESTAMPTZ,
    geom        GEOGRAPHY(Point, 4326),
    details     JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS alerts (
    id          BIGSERIAL PRIMARY KEY,
    event_id    BIGINT NOT NULL REFERENCES events(id),
    risk        SMALLINT NOT NULL CHECK (risk BETWEEN 0 AND 100),
    shap        JSONB DEFAULT '{}'::jsonb,
    summary     TEXT,
    status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','ack','false_positive','tracking','shared')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
