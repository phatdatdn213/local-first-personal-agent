"""HTTP transport boundaries for local model endpoints."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from src.config.settings import LOOPBACK_HOSTS


def create_loopback_http_client(
    base_url: str | None,
    *,
    timeout_seconds: float,
) -> httpx.AsyncClient | None:
    """Disable environment proxies and redirects for an explicit loopback endpoint."""

    if not base_url or urlparse(base_url).hostname not in LOOPBACK_HOSTS:
        return None
    return httpx.AsyncClient(
        timeout=timeout_seconds,
        trust_env=False,
        follow_redirects=False,
    )
