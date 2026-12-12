"""Vercel ASGI entrypoint for the EJRC API and bundled React frontend."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from .app.main import app


WEB_DIST = Path(__file__).resolve().parents[1] / "dist"
if WEB_DIST.is_dir():
    # API routes are registered before this fallback mount, so /api stays on FastAPI.
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
