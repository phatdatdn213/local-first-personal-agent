"""Read-only synthetic app for Phase 12.9 browser qualification."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = REPOSITORY_ROOT / "src" / "interfaces" / "static"
FIXTURE_SCRIPT = REPOSITORY_ROOT / "tests" / "fixtures" / "today-cockpit-visual.mjs"


def create_visual_app() -> FastAPI:
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> str:
        markup = (STATIC_ROOT / "dashboard.html").read_text(encoding="utf-8")
        production_script = (
            '<script\n    type="module"\n'
            '    src="/static/js/app.js?v=20260817-today-cockpit-1"\n'
            "  ></script>"
        )
        visual_script = (
            '<script type="module" '
            'src="/visual/today-cockpit.mjs?v=20260817-today-cockpit-1">'
            "</script>"
        )
        return markup.replace(production_script, visual_script)

    @app.get("/visual/today-cockpit.mjs", response_class=FileResponse)
    def visual_script() -> FileResponse:
        return FileResponse(FIXTURE_SCRIPT, media_type="text/javascript")

    return app
