from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import router
from .insights import router as insights_router
from .mobile import router as mobile_router
from .push import router as push_router
from .dashboard import router as dashboard_router
from .live.routes import router as live_router
from .db import db_status
from .settings import settings

app = FastAPI(title="SeaLens API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(insights_router)
app.include_router(router)
app.include_router(live_router)
app.include_router(dashboard_router)
app.include_router(mobile_router)
app.include_router(push_router)


@app.get("/health")
def health() -> dict:
    db = db_status()
    return {"status": "ok" if db["ok"] else "degraded", "service": "sealens-backend", "db": db}
