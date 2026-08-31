"""Deterministic orchestration for one bounded remote runtime session."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Protocol

from src.core.remote_runtime_plan import RemoteRuntimePlan


class RemoteRuntimeHostError(RuntimeError):
    """Stable host-adapter failure without raw output."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class RuntimePreflight:
    auth_statuses: tuple[int, int, int]
    health_status: int
    capability_status: int
    active_profile: str


@dataclass(frozen=True, slots=True)
class RuntimeCounters:
    request_counts: tuple[tuple[str, int], ...]
    mutation_count: int
    write_count: int
    model_count: int
    cloud_count: int
    external_count: int
    action_counts: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class RuntimeCleanup:
    backend_clean: bool
    serve_clean: bool
    port_clean: bool
    config_clean: bool

    @property
    def complete(self) -> bool:
        return self.backend_clean and self.serve_clean and self.port_clean and self.config_clean


@dataclass(frozen=True, slots=True)
class RuntimeSessionResult:
    status: str
    error_code: str | None
    preflight: RuntimePreflight | None
    counters: RuntimeCounters
    cleanup: RuntimeCleanup
    backup_verified: bool
    retry_count: int = 0
    fallback_count: int = 0

    def safe_document(self) -> dict[str, object]:
        return {
            "backup_verified": self.backup_verified,
            "cleanup": {
                "backend_clean": self.cleanup.backend_clean,
                "complete": self.cleanup.complete,
                "config_clean": self.cleanup.config_clean,
                "port_clean": self.cleanup.port_clean,
                "serve_clean": self.cleanup.serve_clean,
            },
            "counters": {
                "cloud": self.counters.cloud_count,
                "external": self.counters.external_count,
                "model": self.counters.model_count,
                "mutation": self.counters.mutation_count,
                "requests": dict(self.counters.request_counts),
                "writes": self.counters.write_count,
                "actions": dict(self.counters.action_counts),
            },
            "error_code": self.error_code,
            "fallback_count": self.fallback_count,
            "preflight": None
            if self.preflight is None
            else {
                "active_profile": self.preflight.active_profile,
                "auth_statuses": list(self.preflight.auth_statuses),
                "capability_status": self.preflight.capability_status,
                "health_status": self.preflight.health_status,
            },
            "retry_count": self.retry_count,
            "schema_version": "bounded_remote_runtime_evidence.v1",
            "status": self.status,
        }


_ZERO_COUNTERS = RuntimeCounters((), 0, 0, 0, 0, 0)
_UNKNOWN_CLEANUP = RuntimeCleanup(False, False, False, False)


class RemoteRuntimeHost(Protocol):
    def port_available(self, port: int) -> bool: ...

    def load_runtime_context(self, plan: RemoteRuntimePlan) -> object: ...

    def create_and_verify_backup(self, context: object) -> object: ...

    def start_backend(
        self,
        context: object,
        backup_receipt: object,
        port: int,
    ) -> object: ...

    def preflight_backend(
        self,
        context: object,
        backend: object,
        port: int,
    ) -> RuntimePreflight: ...

    def private_serve_available(self) -> bool: ...

    def start_private_serve(self, port: int) -> object: ...

    def wait_for_completion(self, ttl_seconds: int, serve: object) -> str: ...

    def snapshot_counters(self, backend: object) -> RuntimeCounters: ...

    def cleanup(
        self,
        *,
        backend: object | None,
        serve: object | None,
        port: int,
    ) -> RuntimeCleanup: ...


def run_remote_runtime_session(
    plan: RemoteRuntimePlan,
    *,
    approved_fingerprint: str,
    host: RemoteRuntimeHost,
    now: datetime,
    on_ready: Callable[[RuntimePreflight], None] = lambda _preflight: None,
) -> RuntimeSessionResult:
    """Run the exact plan once; always clean only handles created in this call."""

    plan.validate_approval(approved_fingerprint, now=now)
    backend: object | None = None
    serve: object | None = None
    preflight: RuntimePreflight | None = None
    counters = _ZERO_COUNTERS
    backup_verified = False
    status = "failed"
    error_code: str | None = None
    try:
        if not host.port_available(plan.port):
            raise RemoteRuntimeHostError("remote_runtime_port_occupied")
        context = host.load_runtime_context(plan)
        receipt = host.create_and_verify_backup(context)
        backup_verified = True
        backend = host.start_backend(context, receipt, plan.port)
        preflight = host.preflight_backend(context, backend, plan.port)
        if (
            preflight.auth_statuses != (401, 401, 200)
            or preflight.health_status != 200
            or preflight.capability_status != 200
            or preflight.active_profile != plan.profile
        ):
            raise RemoteRuntimeHostError("remote_runtime_preflight_failed")
        if not host.private_serve_available():
            raise RemoteRuntimeHostError("remote_runtime_existing_serve_config")
        serve = host.start_private_serve(plan.port)
        on_ready(preflight)
        outcome = host.wait_for_completion(plan.ttl_seconds, serve)
        counters = host.snapshot_counters(backend)
        expected_actions = tuple(sorted(plan.expected_actions))
        observed_actions = tuple(
            sorted(action for action, count in counters.action_counts for _ in range(count))
        )
        if not expected_actions and (counters.mutation_count or counters.write_count):
            status = "incident_required"
            error_code = "incident_required"
        elif expected_actions and (
            counters.write_count > len(expected_actions)
            or any(action not in expected_actions for action in observed_actions)
        ):
            status = "incident_required"
            error_code = "incident_required"
        elif expected_actions and (
            counters.write_count != len(expected_actions) or observed_actions != expected_actions
        ):
            status = "failed"
            error_code = "remote_runtime_expected_write_incomplete"
        elif outcome == "completed":
            status = "completed"
        elif outcome == "timeout":
            status = "timed_out"
            error_code = "remote_runtime_ttl_expired"
        else:
            raise RemoteRuntimeHostError("remote_runtime_serve_stopped")
    except KeyboardInterrupt:
        status = "cancelled"
        error_code = "remote_runtime_cancelled"
    except RemoteRuntimeHostError as error:
        error_code = error.code
    except Exception:
        error_code = "remote_runtime_internal_error"
    finally:
        if backend is not None:
            try:
                counters = host.snapshot_counters(backend)
            except Exception:
                if error_code is None:
                    status = "failed"
                    error_code = "remote_runtime_counter_failed"
        try:
            cleanup = host.cleanup(backend=backend, serve=serve, port=plan.port)
        except Exception:
            cleanup = _UNKNOWN_CLEANUP
        if not cleanup.complete and status != "incident_required":
            status = "failed"
            error_code = "remote_runtime_cleanup_failed"
    return RuntimeSessionResult(
        status=status,
        error_code=error_code,
        preflight=preflight,
        counters=counters,
        cleanup=cleanup,
        backup_verified=backup_verified,
    )
