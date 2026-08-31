"""Shared pytest fixtures."""

import re
from collections.abc import Callable
from urllib.parse import urljoin

from fastapi.testclient import TestClient
import pytest

DashboardAssetsLoader = Callable[[TestClient], tuple[str, str]]


def load_dashboard_assets(client: TestClient) -> tuple[str, str]:
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    pending = re.findall(
        r"""<script\b[^>]*\bsrc=["']([^"']+)["']""",
        response.text,
        flags=re.IGNORECASE,
    )
    assert pending

    scripts = []
    visited = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        assert path.startswith("/static/")
        asset = client.get(path)
        assert asset.status_code == 200
        assert "javascript" in asset.headers.get("content-type", "")
        scripts.append(asset.text)
        dependencies = re.findall(
            r"""(?:from\s+|import\s*)["']([^"']+\.js(?:\?[^"']*)?)["']""",
            asset.text,
        )
        pending.extend(urljoin(path, dependency) for dependency in dependencies)
    return response.text, "\n".join(scripts)


@pytest.fixture
def dashboard_assets() -> DashboardAssetsLoader:
    return load_dashboard_assets
