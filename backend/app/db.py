from sqlalchemy import create_engine, text

from .settings import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)


def db_status() -> dict:
    """DB 연결과 PostGIS 버전을 확인한다. 실패해도 예외 대신 상태를 돌려준다."""
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT postgis_version()")).scalar()
        return {"ok": True, "postgis": version}
    except Exception as exc:  # noqa: BLE001 - 상태 점검용
        return {"ok": False, "error": type(exc).__name__}
