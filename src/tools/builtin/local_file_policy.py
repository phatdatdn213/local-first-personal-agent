"""Shared fail-closed path policy for built-in local file tools."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

MAX_LOCAL_ROOTS = 256
_BLOCKED_DIR_NAMES = {".git", ".ssh", ".aws", ".gnupg", "secrets"}
_BLOCKED_EXACT_NAMES = {
    ".envrc",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "id_rsa",
    "mcp_servers.json",
}
_BLOCKED_SUFFIXES = {
    ".db",
    ".jks",
    ".kdbx",
    ".key",
    ".keystore",
    ".p12",
    ".pem",
    ".pfx",
    ".ppk",
    ".sqlite",
    ".sqlite3",
}


def resolve_allowed_roots(roots: Sequence[Path]) -> tuple[Path, ...]:
    """Canonicalize and de-duplicate roots with stable shared indices."""

    resolved_roots: list[Path] = []
    for root in roots[:MAX_LOCAL_ROOTS]:
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError):
            continue
        if resolved not in resolved_roots:
            resolved_roots.append(resolved)
    return tuple(resolved_roots)


def is_sensitive_path(path: Path) -> bool:
    """Return whether a lexical or canonical path is blocked from local tools."""

    for part in path.parts:
        lowered = part.lower()
        if lowered in _BLOCKED_DIR_NAMES:
            return True
        if lowered == ".env" or lowered.startswith(".env."):
            return True
        if "credential" in lowered or "token" in lowered or "secret" in lowered:
            return True
    lowered_name = path.name.lower()
    return lowered_name in _BLOCKED_EXACT_NAMES or path.suffix.lower() in _BLOCKED_SUFFIXES


def is_within(path: Path, roots: tuple[Path, ...]) -> bool:
    """Return whether a canonical path is one of, or below, the allowed roots."""

    return any(path == root or path.is_relative_to(root) for root in roots)
