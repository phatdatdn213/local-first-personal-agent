"""Fail-closed activation binding for ChatGPT Secretary connections.

The profile contains identifiers only, never credentials.  Operators must
confirm its deterministic fingerprint before a live activation so switching a
ChatGPT account, app, workspace, or tunnel cannot happen silently.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Mapping, Sequence


class SecretaryActivationScope(StrEnum):
    READ_ONLY = "read_only"
    STAGED_WORK_RESULT = "staged_work_result"
    CONTEXT_EXCHANGE = "context_exchange"
    PERSONAL_OS_RESULT = "personal_os_result"


_ACCOUNT_ALIAS = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_PROFILE_NAME = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_TUNNEL_ID = re.compile(r"^tunnel_[a-z0-9]{32}$")
_APP_ID = re.compile(r"^asdk_app_[a-z0-9]{32}$")
_ORGANIZATION_ID = re.compile(r"^org-[A-Za-z0-9]{8,64}$")
_WORKSPACE_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")

_TOOLS_BY_SCOPE: Mapping[SecretaryActivationScope, frozenset[str]] = {
    SecretaryActivationScope.PERSONAL_OS_RESULT: frozenset(
        {"secretary_stage_personal_os_work_result"}
    ),
    SecretaryActivationScope.READ_ONLY: frozenset(
        {
            "secretary_get_today",
            "secretary_search_memory",
            "secretary_get_project_context",
            "secretary_get_todos",
            "secretary_get_note",
            "secretary_get_recent_work_results",
        }
    ),
    SecretaryActivationScope.STAGED_WORK_RESULT: frozenset({"secretary_stage_work_result"}),
    SecretaryActivationScope.CONTEXT_EXCHANGE: frozenset(
        {
            "secretary_stage_context_package",
            "secretary_consume_context_package",
        }
    ),
}


@dataclass(frozen=True, slots=True)
class SecretaryConnectionProfile:
    account_alias: str
    profile_name: str
    tunnel_id: str
    app_id: str
    organization_id: str
    workspace_id: str
    scope: SecretaryActivationScope

    def __post_init__(self) -> None:
        values = (
            (_ACCOUNT_ALIAS, self.account_alias),
            (_PROFILE_NAME, self.profile_name),
            (_TUNNEL_ID, self.tunnel_id),
            (_APP_ID, self.app_id),
            (_ORGANIZATION_ID, self.organization_id),
            (_WORKSPACE_ID, self.workspace_id),
        )
        if any(pattern.fullmatch(value) is None for pattern, value in values):
            raise ValueError("secretary_connection_profile_invalid")
        if not isinstance(self.scope, SecretaryActivationScope):
            raise ValueError("secretary_connection_scope_invalid")

    @property
    def tool_names(self) -> frozenset[str]:
        return _TOOLS_BY_SCOPE[self.scope]

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(
            {
                "account_alias": self.account_alias,
                "app_id": self.app_id,
                "organization_id": self.organization_id,
                "profile_name": self.profile_name,
                "scope": self.scope.value,
                "tunnel_id": self.tunnel_id,
                "workspace_id": self.workspace_id,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def require_fingerprint(self, expected: object) -> None:
        if (
            not isinstance(expected, str)
            or _FINGERPRINT.fullmatch(expected) is None
            or expected != self.fingerprint
        ):
            raise ValueError("secretary_connection_fingerprint_mismatch")


@dataclass(frozen=True, slots=True)
class SecretaryActivationReport:
    ready: bool
    profile_fingerprint: str
    failures: tuple[str, ...]


def _string_list(value: object) -> frozenset[str] | None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    return frozenset(value)


def evaluate_secretary_activation(
    profile: SecretaryConnectionProfile,
    *,
    expected_profile_fingerprint: object,
    tunnel_status: Mapping[str, object],
    app_status: Mapping[str, object],
    assistant_health_status: object,
    n8n_health_status: object,
    catalog_names: Sequence[object],
) -> SecretaryActivationReport:
    """Evaluate one non-mutating activation snapshot without repair or retry."""

    failures: list[str] = []
    try:
        profile.require_fingerprint(expected_profile_fingerprint)
    except ValueError:
        failures.append("profile_fingerprint_mismatch")

    if not all(
        tunnel_status.get(field) is True for field in ("process_running", "healthy", "ready")
    ):
        failures.append("tunnel_not_ready")
    tunnel = tunnel_status.get("tunnel")
    if not isinstance(tunnel, Mapping) or tunnel.get("id") != profile.tunnel_id:
        failures.append("tunnel_id_mismatch")
        tunnel = {}
    if profile.organization_id not in (_string_list(tunnel.get("organization_ids")) or ()):
        failures.append("organization_not_associated")
    if profile.workspace_id not in (_string_list(tunnel.get("workspace_ids")) or ()):
        failures.append("workspace_not_associated")

    if app_status.get("id") != profile.app_id:
        failures.append("app_id_mismatch")
    if app_status.get("workspace_id") != profile.workspace_id:
        failures.append("app_workspace_mismatch")
    if app_status.get("account_alias") != profile.account_alias:
        failures.append("account_alias_mismatch")

    if type(assistant_health_status) is not int or assistant_health_status != 200:
        failures.append("assistant_not_ready")
    if type(n8n_health_status) is not int or n8n_health_status != 200:
        failures.append("n8n_not_ready")

    catalog = tuple(catalog_names)
    if (
        any(not isinstance(name, str) for name in catalog)
        or len(catalog) != len(set(catalog))
        or frozenset(catalog) != profile.tool_names
    ):
        failures.append("tool_catalog_mismatch")

    return SecretaryActivationReport(
        ready=not failures,
        profile_fingerprint=profile.fingerprint,
        failures=tuple(failures),
    )


__all__ = [
    "SecretaryActivationReport",
    "SecretaryActivationScope",
    "SecretaryConnectionProfile",
    "evaluate_secretary_activation",
]
