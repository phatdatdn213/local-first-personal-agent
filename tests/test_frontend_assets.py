"""Release graph and stale-cache contracts using only synthetic files/HTTP."""

import re
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src.interfaces.api import STATIC_DIR
from src.interfaces.frontend_assets import FrontendAssets

URL = re.compile(r"""["'](/static/[^"'\s]+\.(?:js|css|svg|jpg)\?v=[^"']+)["']""")


def client_for(assets):
    app = FastAPI()
    app.mount("/static", assets)
    app.get("/dashboard")(assets.dashboard)
    return TestClient(app)


def test_production_graph_has_one_url_per_module_and_no_stale_imports():
    assets = FrontendAssets(STATIC_DIR)
    with client_for(assets) as client:
        pending = ["/dashboard"]
        visited = set()
        identities = {}
        graph = {}
        while pending:
            url = pending.pop()
            if url in visited:
                continue
            visited.add(url)
            response = client.get(url)
            assert response.status_code == 200
            if urlsplit(url).path.endswith(".jpg"):
                assert response.headers["content-type"] == "image/jpeg"
                assert response.content.startswith(b"\xff\xd8\xff")
                continue
            refs = URL.findall(response.text)
            graph[urlsplit(url).path] = [urlsplit(ref).path for ref in refs]
            for ref in refs:
                path = urlsplit(ref).path
                assert ref.endswith("?v=" + assets.version)
                assert identities.setdefault(path, ref) == ref
                pending.append(ref)
            if url.endswith(assets.version) and urlsplit(url).path.endswith(".js"):
                # Includes dynamic imports and re-exports, not just the initial loader.
                imports = re.findall(
                    r"""(?:from\s+|import\s*\(?\s*)["']([^"']+\.js(?:\?[^"']*)?)["']""",
                    response.text,
                )
                assert all(
                    value.startswith("/static/") and value.endswith(assets.version)
                    for value in imports
                )
        assert "/static/js/auth.js" in identities
        assert "/static/js/access-capabilities.js" in identities
        assert "/static/js/voice-command-controller.js" in identities
        assert "/static/assets/assistant-portrait.jpg" in identities
        assert len(identities) > 100


def test_editing_only_leaf_invalidates_all_parents_and_keeps_old_snapshot(tmp_path):
    (tmp_path / "dashboard.html").write_text('<script src="/static/app.js?v=old"></script>')
    (tmp_path / "app.js").write_text('import "./leaf.js?v=old"; import("./leaf.js?v=older");')
    (tmp_path / "leaf.js").write_text("export const state = {};")
    old = FrontendAssets(tmp_path)
    (tmp_path / "leaf.js").write_text("export const state = {changed: true};")
    new = FrontendAssets(tmp_path)
    assert old.version != new.version
    with client_for(old) as client:
        assert "changed" not in client.get("/static/leaf.js?v=" + old.version).text
    with client_for(new) as client:
        assert client.get("/static/app.js?v=" + old.version).status_code == 404
        current = client.get("/static/app.js?v=" + new.version)
        assert current.text.count("/static/leaf.js?v=" + new.version) == 2
        assert "old" not in current.text
        assert client.get("/static/leaf.js?v=" + new.version).status_code == 200
        assert client.get("/static/leaf.js?v=" + new.version + "&v=other").status_code == 404
        head = client.head("/static/leaf.js?v=" + new.version)
        assert head.status_code == 200 and head.content == b""
        assert int(head.headers["content-length"]) > 0


def test_missing_reference_and_symlink_fail_closed(tmp_path):
    root = tmp_path / "static"
    root.mkdir()
    (tmp_path / "private.js").write_text("private synthetic")
    (root / "leak.js").symlink_to(tmp_path / "private.js")
    assets = FrontendAssets(root)
    with client_for(assets) as client:
        assert client.get("/static/leak.js").status_code == 404
    (root / "app.js").write_text('import "./missing.js";')
    with pytest.raises(ValueError, match="frontend_asset_reference_missing"):
        FrontendAssets(root)
