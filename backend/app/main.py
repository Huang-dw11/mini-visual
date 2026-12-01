from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import router as api_router
from app.core.config import settings
from app.core.errors import install_error_handlers
from app.deps import configuration_service, experiment_service, telemetry_hub
from app.ws.telemetry import router as ws_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await experiment_service.sync_with_supervisor()
    # Re-sync persisted CRUD state after a backend-only restart.
    await configuration_service.apply_to_supervisor(silent=True)
    await telemetry_hub.start()
    try:
        yield
    finally:
        await telemetry_hub.stop()


app = FastAPI(
    title="Mini-Visual",
    version="0.1.0",
    description="Mininet SRv6 QoS visualization backend",
    lifespan=lifespan,
)
install_error_handlers(app)
app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router)

if settings.frontend_dist.is_dir():
    dist = settings.frontend_dist
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa_fallback(path: str):
        """Serve the Vite SPA and its history-mode routes from :8000."""
        if path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="not found")
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")
