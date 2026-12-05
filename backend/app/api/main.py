"""FastAPI application factory. Versioned API under /api/v1; static UI served from frontend dist."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.security import check_token
from app.core.context import AppContext

log = logging.getLogger(__name__)


def _frontend_dir() -> Path | None:
    import os

    env = os.environ.get("DJIH_FRONTEND_DIR")
    cands = [Path(env)] if env else []
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    cands += [base / "frontend" / "dist", base / "frontend_dist", Path(__file__).resolve().parents[3] / "frontend" / "dist"]
    for c in cands:
        if (c / "index.html").is_file():
            return c
    return None


def create_app(ctx: AppContext | None = None, start_worker: bool | None = None) -> FastAPI:
    from app.core.tls import ensure_ca_bundle

    ensure_ca_bundle()
    ctx = ctx or AppContext()
    run_worker = ctx.settings.run_worker if start_worker is None else start_worker

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = None
        if run_worker:
            from app.workers.runner import Worker

            worker = Worker(ctx)
            worker.start()
        app.state.worker = worker
        yield
        if worker:
            worker.stop()

    app = FastAPI(title="DJ ID Hunter", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.ctx = ctx
    origins = ctx.settings.cors_origins or ["http://localhost:5173", "http://127.0.0.1:5173",
                                            "tauri://localhost", "http://tauri.localhost", "https://tauri.localhost"]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-DJIH-Token", "Range"],
                       expose_headers=["Content-Range", "Accept-Ranges", "Content-Disposition"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        return resp

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_req: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": {"code": "validation_error",
                                                                "message": "invalid input",
                                                                "details": jsonable(exc.errors())}})

    @app.exception_handler(HTTPException)
    async def http_handler(_req: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={"error": detail}, headers=exc.headers)

    @app.get("/health")
    def health():
        return {"ok": True, "version": __version__}

    def auth(request: Request):
        check_token(request, ctx.settings.auth_token)

    from app.api.routes import router
    from app.api.routes_accounts import public_router as oauth_router
    from app.api.routes_accounts import router as acc_router
    from app.api.routes_playlists import router as pl_router

    app.include_router(router, prefix="/api/v1", dependencies=[Depends(auth)])
    app.include_router(pl_router, prefix="/api/v1", dependencies=[Depends(auth)])
    app.include_router(acc_router, prefix="/api/v1", dependencies=[Depends(auth)])
    app.include_router(oauth_router)

    fe = _frontend_dir()
    if fe:
        app.mount("/assets", StaticFiles(directory=fe / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "oauth/")):
                raise HTTPException(404, {"code": "not_found", "message": "not found"})
            f = (fe / path).resolve()
            if path and f.is_file() and f.is_relative_to(fe.resolve()):
                return FileResponse(f)
            return FileResponse(fe / "index.html")
    return app


def jsonable(x):
    import json

    return json.loads(json.dumps(x, default=str))
