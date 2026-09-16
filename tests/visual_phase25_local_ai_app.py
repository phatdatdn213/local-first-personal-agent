"""Database-free visual host for the Phase 25 synthetic workflow matrix."""

import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "interfaces" / "static"
FIXTURE = ROOT / "tests" / "fixtures" / "phase25-local-ai-visual.mjs"
PRODUCTION = re.compile(
    r'  <script\s+type="module"\s+src="/static/js/app\.js\?v=[A-Za-z0-9._-]+"\s*></script>'
)
VISUAL = """  <script
    type="module"
    src="/visual/phase25-local-ai.mjs?v=20260829-phase25-local-ai-2"
  ></script>"""


def create_visual_app() -> FastAPI:
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        markup = (STATIC / "dashboard.html").read_text(encoding="utf-8")
        if len(PRODUCTION.findall(markup)) != 1:
            raise RuntimeError("Phase 25 production entrypoint changed.")
        return PRODUCTION.sub(VISUAL, markup)

    @app.get("/visual/phase25-local-ai.mjs", response_class=FileResponse)
    def fixture() -> FileResponse:
        return FileResponse(FIXTURE, media_type="text/javascript")

    return app


app = create_visual_app()
