"""FastAPI application entrypoint.

Production: ``python -m backend.run_uvicorn`` (or ``npm run start:prod``) serves
the API, the WebSocket stream and the built dashboard (``frontend/dist``) from a
single origin. All deployment knobs are ``NEURO_*`` env vars, see
:class:`backend.app.config.ServerSettings`.
"""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app import __version__
from backend.app.api.routes import router as api_router
from backend.app.api.websocket import router as ws_router
from backend.app.config import DATA_DIR, ensure_data_dirs, settings
from backend.app.logging_setup import configure_logging, get_logger
from backend.app.service import runtime
from backend.app.signal_processing.band_settings import set_enabled_bands
from backend.app.storage.settings_store import settings_store

configure_logging(settings.log_level, settings.log_json)
log = get_logger(__name__)
ensure_data_dirs()


def _restore_settings() -> None:
    saved = settings_store.get()
    try:
        set_enabled_bands(saved.get("enabled_bands") or [])
    except ValueError:
        log.warning("Saved band selection invalid; keeping all bands enabled")


def _auto_connect() -> None:
    mode = settings.auto_connect
    port = settings.serial_port

    def _connect() -> None:
        if mode == "serial":
            try:
                runtime.connect_serial(port)
            except Exception as exc:
                log.warning("Auto-connect to %s failed (%s); falling back to demo", port, exc)
                runtime.connect_demo("alpha")
        elif mode == "demo":
            runtime.connect_demo("alpha")

    if mode:
        threading.Thread(target=_connect, daemon=True, name="auto-connect").start()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _restore_settings()
    log.info(
        "Neuro API %s on %s:%s (data=%s, frontend=%s)",
        __version__,
        settings.host,
        settings.port,
        DATA_DIR,
        "served" if _frontend_dir() else "not built",
    )
    _auto_connect()
    try:
        yield
    finally:
        runtime.shutdown()


app = FastAPI(title="Neuro Biosignal API", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
app.include_router(api_router)
app.include_router(ws_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error — see backend log"})


def _frontend_dir() -> Path | None:
    dist = settings.frontend_dist
    if settings.serve_frontend and dist and (dist / "index.html").is_file():
        return dist
    return None


_dist = _frontend_dir()
if _dist is not None:
    if (_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        """Serve the built dashboard; unknown paths fall back to index.html (client routing)."""
        if full_path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (_dist / full_path).resolve()
        if full_path and candidate.is_file() and _dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html", headers={"Cache-Control": "no-cache"})

else:

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "name": "neuro-project",
            "version": __version__,
            "note": "Educational biosignal prototype — not a medical device",
            "dashboard": "Not built. Run `npm run build` in neuro-project/frontend, or use the Vite dev server.",
        }
