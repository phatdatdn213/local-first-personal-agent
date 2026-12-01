"""Deterministic tool-execution policy and local approval grants."""

from __future__ import annotations

import json
import os
import re
import uuid
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

from src.core.approval_presentation import (
    ApprovalPresentation,
    build_approval_presentation,
)
from src.core.types import DataClassification, SessionMode, ToolCall


class RiskLevel(str, Enum):
    UNKNOWN = "unknown"
    READ_ONLY = "read_only"
    LOCAL_WRITE = "local_write"
    EXTERNAL = "external"
    DESTRUCTIVE = "destructive"
    PRIVILEGED = "privileged"


class PolicyOutcome(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"


class PolicyTool(Protocol):
    name: str
    output_classification: DataClassification
    allowed_session_modes: frozenset[SessionMode]
    persistent_approval_revision: int | None
    persistent_approval_scopes: frozenset[str]

    def risk_for(self, arguments: dict[str, Any]) -> RiskLevel: ...

    def approval_scope(self, arguments: dict[str, Any]) -> str: ...

    def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None: ...

    def sends_data_external(self, arguments: dict[str, Any]) -> bool: ...


def validated_tool_session_modes(tool: object) -> frozenset[SessionMode] | None:
    """Return a non-empty, immutable mode allowlist or fail closed."""

    raw_modes = getattr(tool, "allowed_session_modes", None)
    if (
        not isinstance(raw_modes, frozenset)
        or not raw_modes
        or any(not isinstance(mode, SessionMode) for mode in raw_modes)
    ):
        return None
    return raw_modes


def tool_allows_session_mode(tool: object, session_mode: SessionMode) -> bool:
    """Check mode metadata without trusting malformed tool declarations."""

    modes = validated_tool_session_modes(tool)
    return isinstance(session_mode, SessionMode) and modes is not None and session_mode in modes


@dataclass(frozen=True)
class ApprovalGrant:
    tool_name: str
    scope: str
    risk: str
    origin: str
    policy_revision: int = 0


@dataclass(frozen=True)
class PolicyDecision:
    outcome: PolicyOutcome
    risk: RiskLevel
    scope: str
    reason: str
    allow_always: bool = False
    persistent_scope: str | None = None
    policy_revision: int | None = None


@dataclass
class PendingAction:
    id: str
    tool_call: ToolCall
    risk: RiskLevel
    scope: str
    reason: str
    origin: str
    created_at: str
    allow_always: bool
    persistent_scope: str | None
    policy_revision: int | None
    presentation: ApprovalPresentation

    @classmethod
    def create(
        cls,
        tool_call: ToolCall,
        decision: PolicyDecision,
        origin: str,
    ) -> PendingAction:
        presentation = build_approval_presentation(
            tool_call.name,
            tool_call.arguments,
            risk=decision.risk.value,
            scope=decision.scope,
        )
        return cls(
            id=uuid.uuid4().hex,
            tool_call=deepcopy(tool_call),
            risk=decision.risk,
            scope=decision.scope,
            reason=decision.reason,
            origin=origin,
            created_at=datetime.now(timezone.utc).isoformat(),
            allow_always=decision.allow_always,
            persistent_scope=decision.persistent_scope,
            policy_revision=decision.policy_revision,
            presentation=presentation,
        )

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool_call.name,
            # Public/API callers must never receive a mutable reference to the
            # exact arguments held behind the approval boundary.
            "arguments": deepcopy(self.tool_call.arguments),
            "risk": self.risk.value,
            "scope": self.scope,
            "reason": self.reason,
            "origin": self.origin,
            "created_at": self.created_at,
            "allow_always": self.allow_always,
            "persistent_scope": self.persistent_scope if self.allow_always else None,
            "policy_revision": self.policy_revision if self.allow_always else None,
            "presentation": self.presentation.to_public_dict(),
        }


class ToolExecutionPolicy:
    """Enforce side-effect approval and a non-overridable local-data boundary."""

    GRANT_FILE_VERSION = 2
    _PERSISTENT_SCOPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

    def __init__(
        self,
        grants_path: Path | None = None,
        remote_model: bool = False,
        allow_persistent: bool = True,
    ) -> None:
        self._allow_persistent = allow_persistent
        self._grants_path = grants_path if allow_persistent else None
        self._remote_model = remote_model
        self._lock = RLock()
        self._grants = self._load_grants()

    def _load_grants(self) -> set[ApprovalGrant]:
        if not self._grants_path or not self._grants_path.exists():
            return set()
        try:
            if self._grants_path.stat().st_size > 256 * 1024:
                return set()
            raw = json.loads(self._grants_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return set()
            version = raw.get("version")
            if (
                isinstance(version, bool)
                or not isinstance(version, int)
                or version not in {1, self.GRANT_FILE_VERSION}
            ):
                return set()
            grants = raw.get("grants", [])
            if not isinstance(grants, list):
                return set()
            loaded: set[ApprovalGrant] = set()
            for item in grants:
                if not isinstance(item, dict):
                    continue
                tool_name = item.get("tool_name")
                scope = item.get("scope")
                revision = 0 if version == 1 else item.get("policy_revision")
                if (
                    not isinstance(tool_name, str)
                    or not 0 < len(tool_name) <= 128
                    or not isinstance(scope, str)
                    or not 0 < len(scope) <= 512
                    or item.get("risk") != RiskLevel.LOCAL_WRITE.value
                    or item.get("origin") != "interactive"
                    or isinstance(revision, bool)
                    or not isinstance(revision, int)
                    or not 0 <= revision <= 1_000_000
                ):
                    continue
                loaded.add(
                    ApprovalGrant(
                        tool_name=tool_name,
                        scope=scope,
                        risk=RiskLevel.LOCAL_WRITE.value,
                        origin="interactive",
                        policy_revision=revision,
                    )
                )
            return loaded
        except (OSError, ValueError, TypeError, KeyError):
            # A corrupt policy file must fail closed, never grant permissions.
            return set()

    def _save_grants(self, grants: set[ApprovalGrant]) -> None:
        if not self._grants_path:
            return
        self._grants_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.GRANT_FILE_VERSION,
            "grants": [
                asdict(grant)
                for grant in sorted(
                    grants,
                    key=lambda item: (
                        item.tool_name,
                        item.scope,
                        item.policy_revision,
                    ),
                )
            ],
        }
        temp_path = self._grants_path.with_suffix(
            self._grants_path.suffix + f".{os.getpid()}.{uuid.uuid4().hex}.tmp"
        )
        try:
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            try:
                os.chmod(temp_path, 0o600)
            except OSError:
                pass
            temp_path.replace(self._grants_path)
            try:
                os.chmod(self._grants_path, 0o600)
            except OSError:
                pass
        except Exception:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _persistent_eligibility(
        self,
        tool: PolicyTool,
        arguments: dict[str, Any],
        *,
        risk: RiskLevel,
        origin: str,
    ) -> tuple[str, int] | None:
        if not self._allow_persistent or risk != RiskLevel.LOCAL_WRITE or origin != "interactive":
            return None
        revision = tool.persistent_approval_revision
        declared_scopes = tool.persistent_approval_scopes
        if (
            isinstance(revision, bool)
            or not isinstance(revision, int)
            or revision <= 0
            or revision > 1_000_000
            or not isinstance(declared_scopes, frozenset)
            or not declared_scopes
            or any(
                not isinstance(scope, str)
                or scope == "default"
                or self._PERSISTENT_SCOPE.fullmatch(scope) is None
                for scope in declared_scopes
            )
        ):
            return None
        scope = tool.persistent_approval_scope(arguments)
        if (
            not isinstance(scope, str)
            or scope == "default"
            or self._PERSISTENT_SCOPE.fullmatch(scope) is None
            or scope not in declared_scopes
        ):
            return None
        return scope, revision

    def evaluate(
        self,
        tool: PolicyTool,
        arguments: dict[str, Any],
        context_classification: DataClassification | None = None,
        origin: str = "interactive",
        session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT,
    ) -> PolicyDecision:
        with self._lock:
            if self._grants_path:
                self._grants = self._load_grants()
            return self._evaluate_locked(
                tool,
                arguments,
                context_classification=context_classification,
                origin=origin,
                session_mode=session_mode,
            )

    def _evaluate_locked(
        self,
        tool: PolicyTool,
        arguments: dict[str, Any],
        *,
        context_classification: DataClassification | None,
        origin: str,
        session_mode: SessionMode,
    ) -> PolicyDecision:
        risk = tool.risk_for(arguments)
        scope = tool.approval_scope(arguments)
        if not isinstance(risk, RiskLevel):
            risk = RiskLevel.UNKNOWN
        if not isinstance(scope, str) or not scope or len(scope) > 512:
            scope = "invalid"
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Approval scope không hợp lệ.",
            )
        sends_data_external = tool.sends_data_external(arguments)
        if not isinstance(sends_data_external, bool):
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Khai báo data egress của tool không hợp lệ.",
            )
        if risk == RiskLevel.EXTERNAL:
            sends_data_external = True
        if sends_data_external and risk == RiskLevel.READ_ONLY:
            risk = RiskLevel.EXTERNAL

        if not isinstance(session_mode, SessionMode):
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Session mode không hợp lệ.",
            )
        allowed_session_modes = validated_tool_session_modes(tool)
        if allowed_session_modes is None:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Tool chưa khai báo session mode allowlist hợp lệ.",
            )
        if session_mode not in allowed_session_modes:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Tool không được phép chạy trong session mode hiện tại.",
            )

        if context_classification is None:
            context_classification = session_mode.baseline_classification
        elif not isinstance(context_classification, DataClassification):
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Data classification không hợp lệ.",
            )
        if session_mode == SessionMode.LOCAL_ASSISTANT:
            context_classification = DataClassification.LOCAL_ONLY

        if not isinstance(tool.output_classification, DataClassification):
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Tool chưa khai báo output classification hợp lệ.",
            )

        if (
            session_mode == SessionMode.PUBLIC_RESEARCH
            and tool.output_classification == DataClassification.LOCAL_ONLY
        ):
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Public research không được truy cập dữ liệu local-only.",
            )

        if self._remote_model and tool.output_classification == DataClassification.LOCAL_ONLY:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Model remote không được truy cập dữ liệu local-only.",
            )

        if context_classification == DataClassification.LOCAL_ONLY and sends_data_external:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Dữ liệu local-only không được gửi tới tool bên ngoài.",
            )

        if risk == RiskLevel.UNKNOWN:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Tool chưa được phân loại quyền nên bị từ chối.",
            )

        if risk == RiskLevel.READ_ONLY:
            return PolicyDecision(
                outcome=PolicyOutcome.ALLOW,
                risk=risk,
                scope=scope,
                reason="Tool chỉ đọc.",
            )

        if origin != "interactive":
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                risk=risk,
                scope=scope,
                reason="Background task không được tự tạo quyền ghi mới.",
            )

        persistent = self._persistent_eligibility(
            tool,
            arguments,
            risk=risk,
            origin=origin,
        )
        if persistent is not None:
            persistent_scope, revision = persistent
            grant = ApprovalGrant(
                tool_name=tool.name,
                scope=persistent_scope,
                risk=RiskLevel.LOCAL_WRITE.value,
                origin="interactive",
                policy_revision=revision,
            )
            if grant in self._grants:
                return PolicyDecision(
                    outcome=PolicyOutcome.ALLOW,
                    risk=risk,
                    scope=scope,
                    reason="Đã có policy luôn cho phép cho đúng tool, scope và revision.",
                    allow_always=True,
                    persistent_scope=persistent_scope,
                    policy_revision=revision,
                )

        return PolicyDecision(
            outcome=PolicyOutcome.REQUIRE_APPROVAL,
            risk=risk,
            scope=scope,
            reason=f"Hành động {risk.value} cần người dùng xác nhận.",
            allow_always=persistent is not None,
            persistent_scope=persistent[0] if persistent is not None else None,
            policy_revision=persistent[1] if persistent is not None else None,
        )

    def grant_always(
        self,
        tool: PolicyTool,
        arguments: dict[str, Any],
        *,
        approved_scope: str,
        approved_revision: int,
        origin: str = "interactive",
    ) -> ApprovalGrant:
        with self._lock:
            if self._grants_path:
                self._grants = self._load_grants()
            risk = tool.risk_for(arguments)
            persistent = self._persistent_eligibility(
                tool,
                arguments,
                risk=risk,
                origin=origin,
            )
            if persistent is None:
                raise ValueError("Tool/scope này chưa được opt-in cho policy luôn cho phép.")
            scope, revision = persistent
            if scope != approved_scope or revision != approved_revision:
                raise ValueError(
                    "Persistent scope/revision đã thay đổi sau khi người dùng phê duyệt."
                )
            grant = ApprovalGrant(
                tool_name=tool.name,
                scope=scope,
                risk=RiskLevel.LOCAL_WRITE.value,
                origin="interactive",
                policy_revision=revision,
            )
            if grant in self._grants:
                return grant
            candidate = set(self._grants)
            candidate.add(grant)
            self._save_grants(candidate)
            self._grants = candidate
            return grant

    def revoke(self, tool_name: str, scope: str) -> bool:
        with self._lock:
            if self._grants_path:
                self._grants = self._load_grants()
            matches = {
                grant
                for grant in self._grants
                if grant.tool_name == tool_name and grant.scope == scope
            }
            if not matches:
                return False
            candidate = self._grants.difference(matches)
            self._save_grants(candidate)
            self._grants = candidate
            return True

    def list_grants(self) -> list[ApprovalGrant]:
        with self._lock:
            if self._grants_path:
                self._grants = self._load_grants()
            return sorted(self._grants, key=lambda item: (item.tool_name, item.scope))
