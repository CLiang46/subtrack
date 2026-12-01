"""Application factory. Run from the repo root: uvicorn server.main:app"""
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from server.api.deps import rate_limit
from server.api.routers import auth, data
from server.config import Settings, get_settings
from server.db import models
from server.db.session import get_engine
from server.services.auth import AuthError, BadRequest, Conflict, LockedOut, MFARequired


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    app = FastAPI(title="SubTrack API", version="2.0.0",
                  description="Zero-knowledge subscription analytics: transactions are encrypted per user.")
    app.state.limiters = {}
    if settings:
        app.dependency_overrides[get_settings] = lambda: settings
    s.resolved_secret()  # fail fast in production without a secret
    models.Base.metadata.create_all(get_engine(s.database_url)) if s.env != "prod" else None

    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(MFARequired)
    async def _mfa(_: Request, e: MFARequired):
        return JSONResponse({"detail": "mfa_required"}, 401)

    @app.exception_handler(LockedOut)
    async def _locked(_: Request, e: LockedOut):
        return JSONResponse({"detail": str(e)}, 429, headers={"Retry-After": str(getattr(e, "retry_after", 60))})

    for cls, code in ((AuthError, 401), (Conflict, 409), (BadRequest, 400)):
        def make(code):
            async def h(_: Request, e):
                return JSONResponse({"detail": str(e)}, getattr(e, "status", code))
            return h
        app.add_exception_handler(cls, make(code))

    api = "/api/v1"
    app.include_router(auth.router, prefix=api)
    app.include_router(data.router, prefix=api, dependencies=[Depends(rate_limit)])

    dist = Path(s.frontend_dist)
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = dist / path
            return FileResponse(f if path and f.is_file() and dist in f.resolve().parents else dist / "index.html")
    return app


app = create_app() if __name__ != "__main__" else None
