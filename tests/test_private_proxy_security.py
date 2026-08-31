"""Offline security readiness for a private same-origin reverse proxy."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.interfaces.api import create_app


SPOOFED_PROXY_HEADERS = {
    "Tailscale-User-Login": "attacker@example.invalid",
    "Tailscale-User-Name": "Synthetic Attacker",
    "X-Tailscale-User": "attacker@example.invalid",
    "X-Forwarded-For": "100.64.0.99",
    "X-Forwarded-Host": "public.example.invalid",
    "X-Forwarded-Proto": "https",
    "X-Forwarded-User": "attacker@example.invalid",
}

WRITE_ROUTE_MATRIX = (
    ("POST", "/chat"),
    ("POST", "/approvals/synthetic-action/approve"),
    ("POST", "/approvals/synthetic-action/reject"),
    ("DELETE", "/session"),
    ("DELETE", "/approval-grants/synthetic-tool"),
    (
        "POST",
        "/orchestrator/cloud/handoffs/synthetic-execution/mentor-todo-proposals",
    ),
    ("POST", "/orchestrator/cloud/handoffs"),
    ("POST", "/orchestrator/cloud/handoffs/synthetic-execution/result"),
    (
        "POST",
        "/orchestrator/cloud/handoffs/synthetic-execution/mentor-project-execution/actions",
    ),
    ("POST", "/research-notes/search"),
    ("POST", "/knowledge-search"),
    ("POST", "/ask-my-knowledge/answers"),
    ("POST", "/projects/actions"),
    ("POST", "/activity-history/actions"),
    ("POST", "/inbox/actions"),
)


def make_settings(
    tmp_path: Path,
    *,
    api_key: str = "proxy-readiness-key",
    api_auth_required: bool = True,
) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=api_auth_required,
    )


@pytest.mark.parametrize(
    "host",
    (
        "0.0.0.0",
        "::",
        "100.64.0.1",
        "192.168.1.10",
        "dashboard.example.invalid",
        "http://127.0.0.1",
        "127.0.0.1:8000",
        " 127.0.0.1",
    ),
)
def test_non_loopback_or_non_host_api_bind_fails_closed(host: str) -> None:
    with pytest.raises(ValueError, match="API host phải"):
        Settings(_env_file=None, api_host=host)


@pytest.mark.parametrize("host", ("127.0.0.1", "localhost", "LOCALHOST", "::1"))
def test_only_exact_loopback_api_hosts_are_accepted(host: str) -> None:
    assert Settings(_env_file=None, api_host=host).api_host == host


def test_remote_access_security_defaults_remain_fail_closed(tmp_path: Path) -> None:
    defaults = make_settings(tmp_path)
    assert defaults.api_host == "127.0.0.1"
    assert defaults.api_auth_required is True
    assert defaults.api_key == "proxy-readiness-key"

    missing_key = make_settings(tmp_path, api_key="")
    with TestClient(create_app(missing_key)) as client:
        response = client.get("/todos", headers=SPOOFED_PROXY_HEADERS)

    assert response.status_code == 503
    assert response.json() == {"detail": "Cần cấu hình API_KEY trước khi dùng API."}


def test_spoofed_proxy_identity_cannot_bypass_any_write_route(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected_key = "expected-proxy-key-canary"
    wrong_key = "wrong-proxy-key-canary"
    settings = make_settings(tmp_path, api_key=expected_key)
    caplog.set_level(logging.DEBUG)

    with TestClient(create_app(settings)) as client:
        for method, path in WRITE_ROUTE_MATRIX:
            without_key = client.request(
                method,
                path,
                headers=SPOOFED_PROXY_HEADERS,
                json={},
            )
            wrong = client.request(
                method,
                path,
                headers={**SPOOFED_PROXY_HEADERS, "X-API-Key": wrong_key},
                json={},
            )
            assert without_key.status_code == 401, (method, path, without_key.text)
            assert wrong.status_code == 401, (method, path, wrong.text)
            assert without_key.json() == {"detail": "Invalid API key"}
            assert wrong.json() == {"detail": "Invalid API key"}
            assert expected_key not in str(without_key.request.url)
            assert wrong_key not in str(wrong.request.url)

        dashboard = client.get("/dashboard")

    evidence = "\n".join((dashboard.text, caplog.text))
    assert expected_key not in evidence
    assert wrong_key not in evidence
    for value in SPOOFED_PROXY_HEADERS.values():
        assert value not in evidence


def test_approvals_require_api_key_and_exact_session_boundary(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        no_key = client.get("/approvals", headers=SPOOFED_PROXY_HEADERS)
        no_session = client.get(
            "/approvals",
            headers={"X-API-Key": settings.api_key},
        )
        approve_no_session = client.post(
            "/approvals/synthetic-action/approve",
            headers={"X-API-Key": settings.api_key},
            json={"always_allow": False},
        )

    assert no_key.status_code == 401
    assert no_session.status_code == 400
    assert no_session.json() == {"detail": "Thiếu X-Session-ID."}
    assert approve_no_session.status_code == 400
    assert approve_no_session.json() == {"detail": "Thiếu X-Session-ID."}


def test_dashboard_static_and_api_keep_same_origin_security_contract(
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path)
    foreign_origin = "https://public.example.invalid"
    origin_headers = {"Origin": foreign_origin}
    with TestClient(create_app(settings)) as client:
        dashboard = client.get("/dashboard", headers=origin_headers)
        static_dashboard = client.get(
            "/static/dashboard.html",
            headers=origin_headers,
        )
        api_response = client.get(
            "/todos",
            headers={**origin_headers, "X-API-Key": settings.api_key},
        )
        preflight = client.options(
            "/todos",
            headers={
                **origin_headers,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-API-Key",
            },
        )

    expected_csp = (
        "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "style-src 'self'; script-src 'self'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"
    )
    assert dashboard.status_code == 200
    assert static_dashboard.status_code == 200
    assert api_response.status_code == 200
    assert preflight.status_code == 403
    assert preflight.json()["error_code"] == "access_profile_denied"
    assert dashboard.headers["Content-Security-Policy"] == expected_csp
    assert static_dashboard.headers["Content-Security-Policy"] == expected_csp
    assert "*" not in expected_csp
    assert "http:" not in expected_csp
    assert "https:" not in expected_csp
    for response in (dashboard, static_dashboard, api_response, preflight):
        assert "Access-Control-Allow-Origin" not in response.headers
        assert foreign_origin not in response.headers.values()


def test_application_source_does_not_trust_proxy_identity_headers() -> None:
    interface_root = Path(__file__).resolve().parents[1] / "src" / "interfaces"
    python_source = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(interface_root.rglob("*.py"))
    ).lower()
    for forbidden in (
        "tailscale-user-login",
        "tailscale-user-name",
        "x-tailscale-user",
        "x-forwarded-user",
        "proxyheadersmiddleware",
        "corsmiddleware",
    ):
        assert forbidden not in python_source
