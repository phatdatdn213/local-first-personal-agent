"""Read-only, database-free app for the Phase 14.5 final qualification."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = REPOSITORY_ROOT / "src" / "interfaces" / "static"
FIXTURE_SCRIPT = REPOSITORY_ROOT / "tests" / "fixtures" / "final-qualification-visual.mjs"
PRODUCTION_SCRIPT = """  <script
    type="module"
    src="/static/js/app.js?v=20260831-phase26-release-1"
  ></script>"""
VISUAL_SCRIPT = """  <script
    type="module"
    src="/visual/final-qualification.mjs?v=20260818-phase145-final-1"
  ></script>"""


def create_visual_app() -> FastAPI:
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        markup = (STATIC_ROOT / "dashboard.html").read_text(encoding="utf-8")
        if PRODUCTION_SCRIPT not in markup:
            raise RuntimeError("Phase 14.5 production entrypoint changed.")
        return markup.replace(PRODUCTION_SCRIPT, VISUAL_SCRIPT)

    @app.get("/visual/final-qualification.mjs", response_class=FileResponse)
    def visual_script() -> FileResponse:
        return FileResponse(FIXTURE_SCRIPT, media_type="text/javascript")

    return app
