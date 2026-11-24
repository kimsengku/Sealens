"""학습된 항로·커버리지 맵(GeoJSON)을 PostGIS에 적재한다.

실행(Docker db 실행 중): python -m ml.load_db
접속 주소: 환경변수 SEALENS_PG_DSN (기본 postgresql://sealens:sealens@localhost:5432/sealens, 로컬 개발 전용)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "ml" / "artifacts"
DSN = os.getenv("SEALENS_PG_DSN", "postgresql://sealens:sealens@localhost:5432/sealens")


def main(source: str = "noaa") -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    routes = json.loads((ARTIFACTS / f"routes_{source}.geojson").read_text(encoding="utf-8"))
    cov = json.loads((ARTIFACTS / f"coverage_{source}.geojson").read_text(encoding="utf-8"))
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "db" / "init" / "02_routes_coverage.sql").read_text(encoding="utf-8"))
        cur.execute("DELETE FROM routes WHERE source = %s", (source,))
        cur.execute("DELETE FROM coverage_cells WHERE source = %s", (source,))
        for f in routes["features"]:
            p = f["properties"]
            cur.execute(
                """INSERT INTO routes (route_id, type_group, cluster_id, course, width_nm, n_vessels, source, centerline)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromGeoJSON(%s)::geography)""",
                (p["route_id"], p["group"], int(p["route_id"].split("-")[1]), p["course"], p["width_nm"],
                 p["n_vessels"], source, json.dumps(f["geometry"])))
        for f in cov["features"]:
            p = f["properties"]
            cur.execute(
                """INSERT INTO coverage_cells (status, n_msgs, n_vessels, gap_rate, mean_gap_sec, good_reception, source, cell)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromGeoJSON(%s)::geography)""",
                (p["status"], p["n_msgs"], p["n_vessels"], p["gap_rate"], p["median_interval_sec"],
                 p["status"] == "good", source, json.dumps(f["geometry"])))
        cur.execute("SELECT count(*) FROM routes WHERE source = %s", (source,))
        n_routes = cur.fetchone()[0]
        cur.execute("SELECT status, count(*) FROM coverage_cells WHERE source = %s GROUP BY status ORDER BY status", (source,))
        cells = dict(cur.fetchall())
    print(f"PostGIS 적재 완료: routes {n_routes}개, coverage_cells {cells}")


if __name__ == "__main__":
    main()
