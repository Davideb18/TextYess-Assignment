"""FastAPI application entrypoint serving REST/SSE APIs and the built React SPA."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.brands import router as brands_router
from app.api.studio import router as studio_router
from app.config import settings
from app.db import Database


def create_app(db_path: str | None = None) -> FastAPI:
    resolved_db = db_path or settings.database_path

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        Path(settings.uploads_dir).mkdir(parents=True, exist_ok=True)
        app.state.db = Database(resolved_db)
        yield

    app = FastAPI(
        title="TextYess AI Email Agent",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(brands_router)
    app.include_router(studio_router)

    @app.get("/api/health")
    def health() -> dict[str, object]:
        key_configured = bool(settings.gemini_api_key or os.environ.get("GEMINI_API_KEY"))
        return {
            "status": "ok",
            "gemini_key_configured": key_configured,
            "brand_model": settings.gemini_brand_model,
            "studio_model": settings.gemini_studio_model,
        }

    # Serve production React build when present so `./run.sh` runs on one port
    dist_dir = Path(settings.frontend_dist_dir)
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API route not found.")
            candidate = dist_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
