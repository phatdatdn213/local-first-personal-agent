"""Disposable loopback synthetic app for the Personal OS UX browser matrix."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from starlette.responses import JSONResponse

from src.config.settings import Settings
from src.interfaces import api as api_module
from src.interfaces.api import create_app
from src.interfaces.frontend_assets import FrontendAssets
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.inbox_migrations import migrate_inbox_v1
from src.memory.project_migrations import migrate_projects_v2
from src.tools.registry import create_store
from tests.test_personal_os import setup
from tests.visual_projects_app import SyntheticUnavailableBridge


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=["local_full", "tailnet_work_write"], required=True)
    parser.add_argument("--port", type=int, default=8777)
    parser.add_argument("--asset-release-test", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="personal-os-ux-", dir="/private/tmp") as temporary:
        root = Path(temporary)
        print("SYNTHETIC_ROOT " + temporary, flush=True)
        settings = Settings(
            _env_file=None,
            access_profile=args.profile,
            llm_provider="disabled",
            llm_model="",
            allow_remote_llm=False,
            data_dir=root / "data",
            notes_dir=root / "notes",
            approval_grants_path=root / "grants.json",
            scheduler_receipts_path=root / "scheduler.json",
            scheduler_enabled=False,
            google_calendar_enabled=False,
            api_key="synthetic-personal-os-ux",
            api_auth_required=True,
            remote_write_backup_snapshot_id="c" * 32,
        )
        store, _ = create_store(settings)
        for migrate in (migrate_projects_v2, migrate_activity_history_v1, migrate_inbox_v1):
            migrate(store.db_path, approved=True, verified_backup_snapshot_id="c" * 32)
        service, receipts, note = setup.__wrapped__(root)
        next_assets = None
        if args.asset_release_test:
            static = root / "static"
            shutil.copytree(api_module.STATIC_DIR, static)
            probe = static / "js/access-capabilities.js"
            probe.write_text(
                probe.read_text()
                + '\nglobalThis.__assetProbe = {loads: (globalThis.__assetProbe?.loads || 0) + 1, release: "A"};\n'
            )
            api_module.STATIC_DIR = static
        app = create_app(
            settings,
            personal_os_service=service,
            orchestrator_cloud_bridge=SyntheticUnavailableBridge(),
        )
        if args.asset_release_test:
            # Change only the state-owning leaf; no manual parent/import edits.
            probe.write_text(probe.read_text().replace('release: "A"', 'release: "B"'))
            next_assets = FrontendAssets(static)
        counts: dict[str, int] = {}

        @app.middleware("http")
        async def witness(request, call_next):
            if args.asset_release_test and request.url.path == "/__fixture/release":
                if (
                    request.method != "POST"
                    or request.headers.get("X-UX-Evidence") != "synthetic-personal-os-ux"
                ):
                    return JSONResponse({}, status_code=403)
                assets = next(
                    route.app for route in app.routes if getattr(route, "name", None) == "static"
                )
                assets._assets = next_assets._assets
                assets.version = next_assets.version
                return JSONResponse({"synthetic": True, "version": assets.version})
            if (
                request.url.path == "/health"
                and request.headers.get("X-UX-Evidence") == "synthetic-personal-os-ux"
            ):
                return JSONResponse(
                    {
                        "synthetic": True,
                        "posts": counts,
                        "receipt_states": [
                            s for _, s in receipts.rows(receipts.snapshot()).values()
                        ],
                        "note_contains_replacement": "UX synthetic replacement" in note.read_text(),
                    }
                )
            response = await call_next(request)
            if request.method == "POST":
                key = request.url.path.rsplit("/", 1)[-1] + ":" + str(response.status_code)
                counts[key] = counts.get(key, 0) + 1
            return response

        try:
            uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="error")
        finally:
            print(
                json.dumps(
                    {
                        "synthetic": True,
                        "posts": counts,
                        "receipt_states": [
                            s for _, s in receipts.rows(receipts.snapshot()).values()
                        ],
                        "note_contains_replacement": "UX synthetic replacement" in note.read_text(),
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
