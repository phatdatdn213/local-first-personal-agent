"""Read-only, database-free app for the Phase 14.5 final qualification."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = REPOSITORY_ROOT / "src" / "interfaces" / "static"
FIXTURE_SCRIPT = REPOSITORY_ROOT / "tests" / "fixtures" / "final-qualification-visual.mjs"
PRODUCTION_SCRIPT = re.compile(
    r'  <script\s+type="module"\s+src="/static/js/app\.js\?v=[A-Za-z0-9._-]+"\s*></script>'
)
VISUAL_SCRIPT = """  <script
    type="module"
    src="/visual/final-qualification.mjs?v=20260908-phase33-1"
  ></script>"""


def create_visual_app() -> FastAPI:
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        markup = (STATIC_ROOT / "dashboard.html").read_text(encoding="utf-8")
        if len(PRODUCTION_SCRIPT.findall(markup)) != 1:
            raise RuntimeError("Phase 14.5 production entrypoint changed.")
        return PRODUCTION_SCRIPT.sub(VISUAL_SCRIPT, markup)

    @app.get("/visual/final-qualification.mjs", response_class=FileResponse)
    def visual_script() -> FileResponse:
        return FileResponse(FIXTURE_SCRIPT, media_type="text/javascript")

    return app
