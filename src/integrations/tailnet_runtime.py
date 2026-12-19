"""Owned macOS/Uvicorn/Tailscale adapters for bounded runtime sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Any, BinaryIO, Callable
import urllib.error
import urllib.request

import uvicorn

from src.config.model_baseline import REFERENCE_LOCAL_CHAT_MODEL

from src.config.settings import Settings, get_settings
from src.core.access_profile import AccessProfile, is_tailnet_api_key
from src.core.remote_runtime_plan import RemoteRuntimePlan
from src.services.backup import BackupMetadata, BackupService
from src.services.remote_runtime_session import (
    RemoteRuntimeHostError,
    RuntimeCleanup,
    RuntimeCounters,
    RuntimePreflight,
)


_KEYCHAIN_SERVICE = "ai-agent-runtime-migration-backup"
_KEYCHAIN_ACCOUNT = "phase10-local-inbox-20260813"
_HTTP_MAX_BYTES = 64 * 1024
_TAILSCALE_EXECUTABLE = Path("/usr/local/bin/tailscale")
_SERVE_START_TIMEOUT_SECONDS = 30
_SAFE_REJECTION_TERMS = (
    "error",
    "failed",
    "serve",
    "funnel",
    "https",
    "feature",
    "enable",
    "certificate",
    "permission",
    "denied",
    "sudo",
    "root",
    "connect",
    "backend",
    "localapi",
    "preferences",
    "session",
    "watch",
    "config",
    "changing",
    "invalid",
    "usage",
    "unsupported",
    "terminal",
    "target",
    "proxy",
    "already",
    "running",
    "logged",
    "tailnet",
    "dns",
    "available",
    "unexpected",
    "eof",
    "context",
    "canceled",
    "requires",
    "cannot",
)


@dataclass(slots=True)
class _RuntimeContext:
    plan: RemoteRuntimePlan
    settings: Settings
    passphrase: str
    backup_service: BackupService


@dataclass(frozen=True, slots=True)
class _BackupReceipt:
    path: Path
    metadata: BackupMetadata


class _CountingApp:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.counts: dict[str, int] = {}
        self._lock = threading.Lock()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            method = str(scope.get("method", "UNKNOWN")).upper()
            with self._lock:
                self.counts[method] = self.counts.get(method, 0) + 1
        await self.app(scope, receive, send)


@dataclass(slots=True)
class _BackendHandle:
    app: Any
    counting_app: _CountingApp
    server: uvicorn.Server
    thread: threading.Thread
    tailnet_identity: tuple[str, str]


@dataclass(slots=True)
class _ServeHandle:
    process: subprocess.Popen[bytes]
    output: bytearray
    drain_thread: threading.Thread


def _stop_owned_process_group(process: subprocess.Popen[bytes]) -> bool:
    """Stop the exact session created for Serve, including shell children."""

    if process.poll() is not None:
        return True
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return process.poll() is not None
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            return False
    return process.poll() is not None


def _safe_serve_failure_code(return_code: int | None, output: bytes) -> str:
    """Map raw CLI failure text to a fixed non-sensitive code."""

    lowered = output.decode("utf-8", errors="replace").lower()
    if return_code == 0:
        return "remote_runtime_serve_foreground_exited"
    if not lowered.strip():
        return "remote_runtime_serve_rejected_empty"
    if "missing sessionid" in lowered:
        return "remote_runtime_serve_session_unavailable"
    if "preferences" in lowered:
        return "remote_runtime_serve_preferences_unavailable"
    if "not logged" in lowered or "logged out" in lowered:
        return "remote_runtime_serve_not_logged_in"
    if "not running" in lowered or "not connected" in lowered:
        return "remote_runtime_serve_not_connected"
    if "watchipnbus" in lowered or "watch ipn" in lowered:
        return "remote_runtime_serve_watcher_failed"
    if "another client" in lowered:
        return "remote_runtime_serve_config_conflict"
    if "certificate" in lowered or "https feature" in lowered:
        return "remote_runtime_serve_https_unavailable"
    if "feature" in lowered and ("disabled" in lowered or "not enabled" in lowered):
        return "remote_runtime_serve_feature_disabled"
    if "not supported" in lowered or "unsupported" in lowered:
        return "remote_runtime_serve_unsupported"
    if "context canceled" in lowered or "unexpected eof" in lowered:
        return "remote_runtime_serve_context_closed"
    if (
        "permission denied" in lowered
        or "not permitted" in lowered
        or "access denied" in lowered
        or "requires sudo" in lowered
    ):
        return "remote_runtime_serve_permission_denied"
    if "localapi" in lowered or "failed to connect" in lowered:
        return "remote_runtime_serve_local_api_failed"
    if "invalid" in lowered or "usage" in lowered:
        return "remote_runtime_serve_invocation_invalid"
    if return_code is None:
        return "remote_runtime_serve_config_timeout"
    if return_code < 0:
        return "remote_runtime_serve_signal_exit"
    mask = sum(1 << index for index, term in enumerate(_SAFE_REJECTION_TERMS) if term in lowered)
    return f"remote_runtime_serve_rejected_{mask:010x}"


def _append_bounded(target: bytearray, source: bytes) -> None:
    remaining = _HTTP_MAX_BYTES - len(target)
    if remaining > 0:
        target.extend(source[:remaining])


def _drain_process_output(stream: BinaryIO, target: bytearray) -> None:
    """Consume all CLI output while retaining only a bounded in-memory prefix."""

    while chunk := stream.read(4096):
        _append_bounded(target, chunk)


def _safe_process(
    arguments: list[str], *, timeout: float = 10
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            arguments,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RemoteRuntimeHostError("remote_runtime_host_command_failed") from error


def _tailscale_arguments(*arguments: str) -> list[str]:
    # The installed wrapper is the locally supported CLI entry point. Its whole
    # new process group is owned and stopped, including its app-binary child.
    if not _TAILSCALE_EXECUTABLE.is_file():
        raise RemoteRuntimeHostError("remote_runtime_tailscale_unavailable")
    return [str(_TAILSCALE_EXECUTABLE), *arguments]


def _foreground_serve_arguments(port: int) -> list[str]:
    return _tailscale_arguments("serve", f"http://127.0.0.1:{port}")


def _status_document_has_no_config(document: object) -> bool:
    if not isinstance(document, dict):
        return False
    if document.keys() - {"TCP", "Web", "Foreground", "Services", "AllowFunnel"}:
        return False
    for field in ("TCP", "Web", "Foreground", "Services"):
        value = document.get(field)
        if value is not None and (not isinstance(value, dict) or bool(value)):
            return False
    allow_funnel = document.get("AllowFunnel")
    if allow_funnel is not None:
        if not isinstance(allow_funnel, dict):
            return False
        if any(bool(value) for value in allow_funnel.values()):
            return False
    return True


def _tailscale_document(*arguments: str, timeout: float = 10) -> dict[str, Any] | None:
    completed = _safe_process(_tailscale_arguments(*arguments), timeout=timeout)
    if completed.returncode != 0 or len(completed.stdout) > _HTTP_MAX_BYTES:
        return None
    try:
        document = json.loads(completed.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return document if isinstance(document, dict) else None


def _status_has_no_config(command: str) -> bool:
    return _status_document_has_no_config(_tailscale_document(command, "status", "--json"))


def _tailnet_identity(document: dict[str, Any]) -> tuple[str, str]:
    try:
        node_id = document["Self"]["ID"]
        dns_name = document["Self"]["DNSName"]
    except (KeyError, TypeError) as error:
        raise RemoteRuntimeHostError("remote_runtime_tailscale_status_invalid") from error
    if not isinstance(node_id, str) or not node_id or not isinstance(dns_name, str):
        raise RemoteRuntimeHostError("remote_runtime_tailscale_status_invalid")
    normalized = dns_name.lower().rstrip(".")
    labels = normalized.split(".")
    if (
        len(normalized) > 253
        or len(labels) < 3
        or any(not label or len(label) > 63 for label in labels)
        or any(
            not all(
                character.isascii() and (character.isalnum() or character == "-")
                for character in label
            )
            or label.startswith("-")
            or label.endswith("-")
            for label in labels
        )
    ):
        raise RemoteRuntimeHostError("remote_runtime_tailscale_status_invalid")
    return node_id, normalized


def _is_exact_foreground_serve(config: dict[str, Any], dns_name: str, port: int) -> bool:
    foreground = config.get("Foreground")
    if config.keys() != {"Foreground"} or not isinstance(foreground, dict) or len(foreground) != 1:
        return False
    session = next(iter(foreground.values()))
    return isinstance(session, dict) and session == {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {
            f"{dns_name}:443": {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{port}"}}},
        },
    }


class LocalTailnetRuntimeHost:
    """Real one-shot host adapter. Raw subprocess and HTTP bodies never escape."""

    def __init__(
        self, *, enable_data_deletion: bool = False, enable_local_chat: bool = False
    ) -> None:
        self._enable_data_deletion = enable_data_deletion
        self._enable_local_chat = enable_local_chat

    def port_available(self, port: int) -> bool:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
        finally:
            probe.close()
        return True

    @staticmethod
    def port_has_no_listener(port: int) -> bool:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.settimeout(0.25)
        try:
            return probe.connect_ex(("127.0.0.1", port)) != 0
        finally:
            probe.close()

    def load_runtime_context(self, plan: RemoteRuntimePlan) -> object:
        settings = get_settings()
        if not settings.api_auth_required or not is_tailnet_api_key(settings.api_key):
            raise RemoteRuntimeHostError("remote_runtime_api_key_invalid")
        completed = _safe_process(
            [
                "security",
                "find-generic-password",
                "-s",
                _KEYCHAIN_SERVICE,
                "-a",
                _KEYCHAIN_ACCOUNT,
                "-w",
            ],
            timeout=120,
        )
        if completed.returncode != 0:
            raise RemoteRuntimeHostError("remote_runtime_keychain_failed")
        passphrase = completed.stdout.decode("utf-8", errors="strict").rstrip("\n")
        if not passphrase:
            raise RemoteRuntimeHostError("remote_runtime_keychain_failed")
        return _RuntimeContext(
            plan=plan,
            settings=settings,
            passphrase=passphrase,
            backup_service=BackupService(
                settings.data_dir,
                settings.notes_dir,
                settings.effective_scheduler_receipts_path,
            ),
        )

    def create_and_verify_backup(self, context: object) -> object:
        if not isinstance(context, _RuntimeContext):
            raise RemoteRuntimeHostError("remote_runtime_context_invalid")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        archive = (
            Path.cwd().resolve()
            / "runtime-backups"
            / (f"bounded-work-{stamp}-{context.plan.fingerprint[:8]}.tlbackup")
        )
        try:
            created = context.backup_service.create(
                archive,
                context.passphrase,
                confirmed_stopped=True,
            )
            verified = context.backup_service.verify(archive, context.passphrase)
        except Exception as error:
            raise RemoteRuntimeHostError("remote_runtime_backup_failed") from error
        if created != verified:
            raise RemoteRuntimeHostError("remote_runtime_backup_verify_failed")
        return _BackupReceipt(archive, verified)

    def start_backend(
        self,
        context: object,
        backup_receipt: object,
        port: int,
    ) -> object:
        if not isinstance(context, _RuntimeContext) or not isinstance(
            backup_receipt, _BackupReceipt
        ):
            raise RemoteRuntimeHostError("remote_runtime_context_invalid")
        from src.interfaces.api import create_app

        status = _tailscale_document("status", "--json")
        if status is None:
            raise RemoteRuntimeHostError("remote_runtime_tailscale_status_failed")
        identity = _tailnet_identity(status)
        allowed_hosts = context.settings.allowed_api_hosts | {identity[1]}
        settings = context.settings.model_copy(
            update={
                "access_profile": AccessProfile.TAILNET_WORK_WRITE,
                "allow_remote_llm": False,
                "api_allowed_hosts": ",".join(sorted(allowed_hosts)),
                "api_host": "127.0.0.1",
                "google_calendar_enabled": False,
                "llm_model": REFERENCE_LOCAL_CHAT_MODEL if self._enable_local_chat else "",
                "llm_provider": "ollama" if self._enable_local_chat else "disabled",
                "llm_max_retries": 0,
                "ollama_base_url": "http://127.0.0.1:11434/v1",
                "remote_write_backup_snapshot_id": backup_receipt.metadata.snapshot_id,
                "scheduler_enabled": False,
            }
        )
        backup_directory = backup_receipt.path.parent

        def deletion_backup() -> str:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            archive = backup_directory / f"before-data-deletion-{stamp}.tlbackup"
            created = context.backup_service.create_online_consistent(archive, context.passphrase)
            if context.backup_service.verify(archive, context.passphrase) != created:
                raise RemoteRuntimeHostError("remote_runtime_backup_verify_failed")
            return created.snapshot_id

        app = create_app(
            settings,
            data_deletion_backup=deletion_backup if self._enable_data_deletion else None,
            enable_tailnet_local_chat=self._enable_local_chat,
        )
        counting_app = _CountingApp(app)
        server = uvicorn.Server(
            uvicorn.Config(
                counting_app,
                host="127.0.0.1",
                port=port,
                access_log=False,
                log_level="critical",
            )
        )
        thread = threading.Thread(target=server.run, name="bounded-runtime-backend")
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        if not server.started:
            server.should_exit = True
            thread.join(timeout=5)
            raise RemoteRuntimeHostError("remote_runtime_backend_start_failed")
        return _BackendHandle(app, counting_app, server, thread, identity)

    @staticmethod
    def _request(port: int, path: str, api_key: str | None) -> tuple[int, bytes]:
        headers = {} if api_key is None else {"X-API-Key": api_key}
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                body = response.read(_HTTP_MAX_BYTES + 1)
                if len(body) > _HTTP_MAX_BYTES:
                    raise RemoteRuntimeHostError("remote_runtime_http_oversized")
                return response.status, body
        except urllib.error.HTTPError as error:
            error.read(_HTTP_MAX_BYTES)
            return error.code, b""
        except (OSError, urllib.error.URLError) as error:
            raise RemoteRuntimeHostError("remote_runtime_http_failed") from error

    def preflight_backend(
        self,
        context: object,
        backend: object,
        port: int,
    ) -> RuntimePreflight:
        if not isinstance(context, _RuntimeContext) or not isinstance(backend, _BackendHandle):
            raise RemoteRuntimeHostError("remote_runtime_context_invalid")
        missing, _ = self._request(port, "/access-capabilities", None)
        wrong, _ = self._request(port, "/access-capabilities", "0" * 32)
        capability_status, body = self._request(
            port,
            "/access-capabilities",
            context.settings.api_key,
        )
        health_status, _ = self._request(port, "/health", context.settings.api_key)
        try:
            capability = json.loads(body)
            profile = capability["profile"]
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise RemoteRuntimeHostError("remote_runtime_capability_invalid") from error
        return RuntimePreflight(
            auth_statuses=(missing, wrong, capability_status),
            health_status=health_status,
            capability_status=capability_status,
            active_profile=profile if isinstance(profile, str) else "invalid",
        )

    def private_serve_available(self) -> bool:
        return _status_has_no_config("serve") and _status_has_no_config("funnel")

    def _recovery_configs(
        self,
        backend: object,
    ) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
        if not isinstance(backend, _BackendHandle):
            raise RemoteRuntimeHostError("remote_runtime_backend_invalid")
        try:
            status = _tailscale_document("status", "--json", timeout=3)
        except RemoteRuntimeHostError:
            return None
        if status is None or status.get("BackendState") != "Running":
            return None
        identity = _tailnet_identity(status)
        if identity != backend.tailnet_identity:
            raise RemoteRuntimeHostError("remote_runtime_tailnet_identity_changed")
        if status["Self"].get("Online") is not True:
            return None
        try:
            serve = _tailscale_document("serve", "status", "--json", timeout=3)
            funnel = _tailscale_document("funnel", "status", "--json", timeout=3)
        except RemoteRuntimeHostError:
            return None
        if serve is None or funnel is None:
            return None
        return identity[1], serve, funnel

    def private_serve_recovery_ready(self, backend: object) -> bool:
        configs = self._recovery_configs(backend)
        if configs is None:
            return False
        _, serve, funnel = configs
        if not (_status_document_has_no_config(serve) and _status_document_has_no_config(funnel)):
            raise RemoteRuntimeHostError("remote_runtime_existing_serve_config")
        return True

    def verify_recovered_private_serve(self, backend: object, serve: object, port: int) -> bool:
        configs = self._recovery_configs(backend)
        if (
            configs is None
            or not isinstance(serve, _ServeHandle)
            or serve.process.poll() is not None
        ):
            return False
        dns_name, active_serve, active_funnel = configs
        if _status_document_has_no_config(active_serve) and _status_document_has_no_config(
            active_funnel
        ):
            return False
        # Both CLI commands show the complete configuration, including private Serve.
        if not all(
            _is_exact_foreground_serve(config, dns_name, port)
            for config in (active_serve, active_funnel)
        ):
            raise RemoteRuntimeHostError("remote_runtime_recovered_serve_config_unexpected")
        return True

    def start_private_serve(
        self,
        port: int,
        *,
        stop_requested: Callable[[], bool] = lambda: False,
    ) -> object:
        if stop_requested():
            raise RemoteRuntimeHostError("remote_runtime_serve_start_cancelled")
        try:
            process = subprocess.Popen(
                _foreground_serve_arguments(port),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as error:
            raise RemoteRuntimeHostError("remote_runtime_serve_start_failed") from error
        if process.stdout is None:
            _stop_owned_process_group(process)
            raise RemoteRuntimeHostError("remote_runtime_serve_capture_failed")
        startup_output = bytearray()
        drain_thread = threading.Thread(
            target=_drain_process_output,
            args=(process.stdout, startup_output),
            name="bounded-runtime-serve-output",
            daemon=True,
        )
        drain_thread.start()
        handle = _ServeHandle(process, startup_output, drain_thread)
        deadline = time.monotonic() + _SERVE_START_TIMEOUT_SECONDS
        try:
            while not stop_requested() and process.poll() is None:
                if not _status_has_no_config("serve") and process.poll() is None:
                    if not stop_requested():
                        return handle
                    break
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        except RemoteRuntimeHostError:
            if not self.stop_private_serve(handle):
                raise RemoteRuntimeHostError("remote_runtime_serve_cleanup_failed") from None
            raise
        if not self.stop_private_serve(handle):
            raise RemoteRuntimeHostError("remote_runtime_serve_cleanup_failed")
        if stop_requested():
            raise RemoteRuntimeHostError("remote_runtime_serve_start_cancelled")
        raise RemoteRuntimeHostError(
            _safe_serve_failure_code(process.returncode, bytes(startup_output))
        )

    def wait_for_completion(self, ttl_seconds: int, serve: object) -> str:
        if not isinstance(serve, _ServeHandle):
            raise RemoteRuntimeHostError("remote_runtime_serve_invalid")
        deadline = time.monotonic() + ttl_seconds
        stdin_open = True
        while time.monotonic() < deadline:
            if serve.process.poll() is not None:
                return "serve_stopped"
            if stdin_open:
                ready, _, _ = select.select([sys.stdin], [], [], 0.25)
                if ready:
                    if sys.stdin.readline() != "":
                        return "completed"
                    stdin_open = False
            else:
                time.sleep(0.25)
        return "timeout"

    def snapshot_counters(self, backend: object) -> RuntimeCounters:
        if not isinstance(backend, _BackendHandle):
            raise RemoteRuntimeHostError("remote_runtime_backend_invalid")
        counts = tuple(sorted(backend.counting_app.counts.items()))
        mutation_count = sum(
            count for method, count in counts if method in {"POST", "PUT", "PATCH", "DELETE"}
        )
        services = (
            getattr(backend.app.state, "remote_todo_write_service", None),
            getattr(backend.app.state, "remote_project_write_service", None),
            getattr(backend.app.state, "remote_calendar_write_service", None),
            getattr(backend.app.state, "remote_inbox_capture_service", None),
            getattr(backend.app.state, "remote_activity_write_service", None),
        )
        write_count = sum(
            int(getattr(service, "write_count", 0)) for service in services if service is not None
        )
        totals: dict[str, int] = {}
        for service in services:
            for action, count in getattr(service, "action_counts", ()) if service else ():
                totals[action] = totals.get(action, 0) + int(count)
        action_counts = tuple(sorted(totals.items()))
        return RuntimeCounters(
            counts,
            mutation_count,
            write_count,
            0,
            0,
            0,
            action_counts,
        )

    def cleanup(
        self,
        *,
        backend: object | None,
        serve: object | None,
        port: int,
    ) -> RuntimeCleanup:
        serve_clean = serve is None or self.stop_private_serve(serve)
        backend_clean = backend is None
        if isinstance(backend, _BackendHandle):
            backend.server.should_exit = True
            backend.thread.join(timeout=10)
            backend_clean = not backend.thread.is_alive()
        config_clean = True
        if serve is not None:
            try:
                config_clean = self.private_serve_available()
            except RemoteRuntimeHostError:
                config_clean = False
        return RuntimeCleanup(
            backend_clean=backend_clean,
            serve_clean=serve_clean,
            port_clean=True if backend is None else self.port_has_no_listener(port),
            config_clean=config_clean,
        )

    @staticmethod
    def stop_private_serve(serve: object) -> bool:
        if not isinstance(serve, _ServeHandle):
            return False
        stopped = _stop_owned_process_group(serve.process)
        serve.drain_thread.join(timeout=2)
        return stopped and not serve.drain_thread.is_alive()
