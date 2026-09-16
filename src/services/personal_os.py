"""Selected external Markdown transactions; no managed-note adoption or egress."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Iterator, Mapping

from pydantic import ValidationError

from src.core.context_exchange import PersonalOSSource, WorkContextV1, WorkResultV1
from src.memory.repositories.personal_os_receipt import PersonalOSReceiptRepository

_LIMIT = 128 * 1024


class PersonalOSError(ValueError):
    """Safe code only; no filesystem path, payload or underlying error."""


@dataclass(frozen=True)
class PersonalOSErrorView:
    error_code: str
    message: str
    status_code: int


def personal_os_error(error: Exception) -> PersonalOSErrorView:
    """One bounded error owner for local API/CLI and approval presentation."""
    code = getattr(error, "code", str(error))
    category = "storage_unavailable"
    if isinstance(error, ValidationError) or code in {
        "personal_os_package_too_large",
        "personal_os_patch_invalid",
        "personal_os_inputs_invalid",
        "personal_os_section_denied",
        "personal_os_source_denied",
        "personal_os_context_authority_denied",
        "personal_os_result_authority_denied",
        "personal_os_source_authority_denied",
    }:
        category = "invalid_input"
    elif code in {
        "personal_os_source_conflict",
        "personal_os_source_changed",
        "personal_os_binding_changed",
    }:
        category = "stale_source"
    elif code in {
        "personal_os_context_missing_or_expired",
        "personal_os_expired",
        "personal_os_pending_unavailable",
    }:
        category = "expired"
    elif code in {
        "personal_os_receipt_unavailable_or_replayed",
        "personal_os_replayed",
        "knowledge_receipt_consumed",
    }:
        category = "replayed"
    elif code in {"personal_os_pending_capacity", "personal_os_context_capacity"}:
        category = "capacity"
    elif code in {"personal_os_apply_needs_review", "personal_os_readback_failed"}:
        category = "needs_review"
    messages = {
        "invalid_input": "Nội dung chưa hợp lệ. Kiểm tra các trường rồi sửa bản nháp.",
        "stale_source": "Nguồn đã thay đổi. Đọc lại nguồn, dựng diff mới và duyệt riêng.",
        "expired": "Phiên đã hết hạn. Giữ bản nháp, đọc lại nguồn trước khi tạo đề xuất mới.",
        "replayed": "Yêu cầu đã được tiếp nhận. Kiểm tra trạng thái; không tạo bản sao.",
        "capacity": "Đã đầy việc chờ duyệt. Xử lý các đề xuất đang chờ rồi tiếp tục.",
        "storage_unavailable": "Không đọc được nguồn hoặc nhật ký. Kiểm tra dịch vụ trước khi gửi lại.",
        "needs_review": "Cần kiểm tra kết quả ghi và nhật ký. Không gửi lại yêu cầu.",
    }
    if code in {"personal_os_" + name for name in messages}:
        category = code.removeprefix("personal_os_")
    return PersonalOSErrorView(
        category,
        messages[category],
        422 if category == "invalid_input" else 409,
    )


@dataclass(frozen=True)
class PersonalOSNoteRule:
    # Trusted operator configuration, never populated from request/note labels.
    section: str
    classification: str = "local_only"


@dataclass(frozen=True)
class PersonalOSSnapshot:
    source: PersonalOSSource
    content: str


@dataclass(frozen=True)
class PersonalOSPatch:
    request_id: str
    source: PersonalOSSource
    target: str
    before: bytes
    after: bytes
    diff: str
    review: tuple[tuple[str, str], ...]


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def replace_section(text: str, section: str, replacement: str) -> str:
    # Replace only the body of one top-level section, never frontmatter.
    heading = f"## {section}\n"
    if len(re.findall(r"(?m)^" + re.escape(heading), text)) != 1 or re.search(
        r"(?m)^#{1,2} |^---\s*$", replacement
    ):
        raise PersonalOSError("personal_os_patch_invalid")
    match = re.search(r"(?m)^" + re.escape(heading), text)
    assert match is not None
    start = match.end()
    frontmatter_end = text.find("\n---\n", 4) + 5 if text.startswith("---\n") else 0
    if start <= frontmatter_end:
        raise PersonalOSError("personal_os_patch_invalid")
    boundary = re.search(r"(?m)^#{1,2} ", text[start:])
    end = start + boundary.start() if boundary else len(text)
    after = text[:start] + replacement.rstrip("\n") + "\n\n" + text[end:]
    return after


class PersonalOSService:
    def __init__(
        self,
        root: Path,
        vault_id: str,
        rules: Mapping[str, PersonalOSNoteRule],
        receipts: PersonalOSReceiptRepository,
    ) -> None:
        if not root.is_absolute() or not re.fullmatch(r"[a-z0-9_-]{1,64}", vault_id):
            raise PersonalOSError("personal_os_binding_invalid")
        self.root = root
        self.vault_id = vault_id
        self.rules = MappingProxyType(dict(rules))
        self.receipts = receipts
        self._patches: dict[str, PersonalOSPatch] = {}
        with self._directory(root.parts[1:]) as fd:
            info = os.fstat(fd)
            self._identity = (info.st_dev, info.st_ino)

    @staticmethod
    @contextmanager
    def _directory(parts: tuple[str, ...]) -> Iterator[int]:
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in parts:
                new = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = new
            yield fd
        except OSError:
            raise PersonalOSError("personal_os_source_unavailable") from None
        finally:
            os.close(fd)

    def _validate(self, target: str) -> tuple[str, ...]:
        parts = PurePosixPath(target).parts
        if (
            target not in self.rules
            or not parts
            or target != "/".join(parts)
            or any(p in {".", "..", "90_ARCHIVE", "AI_CRM"} or p.startswith(".") for p in parts)
            or not target.endswith(".md")
            or target.startswith("/")
            or "\\" in target
            or self.rules[target].classification not in {"personal", "public", "local_only"}
        ):
            raise PersonalOSError("personal_os_source_denied")
        return parts

    @contextmanager
    def _parent(self, target: str) -> Iterator[tuple[int, str]]:
        parts = self._validate(target)
        with self._directory(self.root.parts[1:]) as root_fd:
            info = os.fstat(root_fd)
            if (info.st_dev, info.st_ino) != self._identity:
                raise PersonalOSError("personal_os_binding_changed")
            fd = os.dup(root_fd)
            try:
                for part in parts[:-1]:
                    new = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    os.close(fd)
                    fd = new
                yield fd, parts[-1]
            except OSError:
                raise PersonalOSError("personal_os_source_unavailable") from None
            finally:
                os.close(fd)

    @staticmethod
    def _read(fd: int, leaf: str) -> bytes:
        handle = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            before = os.fstat(handle)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > _LIMIT:
                raise PersonalOSError("personal_os_topology_invalid")
            with os.fdopen(os.dup(handle), "rb") as stream:
                data = stream.read(_LIMIT + 1)
            after = os.fstat(handle)
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_size,
                after.st_mtime_ns,
                after.st_ctime_ns,
            ) or len(data) > _LIMIT:
                raise PersonalOSError("personal_os_source_changed")
            data.decode("utf-8")
            return data
        except UnicodeError:
            raise PersonalOSError("personal_os_encoding_invalid") from None
        finally:
            os.close(handle)

    def read(self, target: str) -> PersonalOSSnapshot:
        with self._parent(target) as (fd, leaf):
            data = self._read(fd, leaf)
        return PersonalOSSnapshot(
            PersonalOSSource(
                source_id=f"{self.vault_id}:{target}",
                version=_hash(data),
                read_at=datetime.now(timezone.utc).isoformat(),
            ),
            data.decode("utf-8"),
        )

    def context(self, target: str, values: Mapping[str, Any]) -> WorkContextV1:
        current = self.read(target)
        if "source" in values or "source_content" in values:
            raise PersonalOSError("personal_os_source_authority_denied")
        package = WorkContextV1.model_validate(
            {**values, "source": current.source, "source_content": current.content}
        )
        if current.source not in package.authoritative_inputs:
            # Read timestamps differ: source identity/version is the authoritative binding.
            if not any(
                s.source_id == current.source.source_id and s.version == current.source.version
                for s in package.authoritative_inputs
            ):
                raise PersonalOSError("personal_os_inputs_invalid")
        for source in package.authoritative_inputs:
            prefix, sep, path = source.source_id.partition(":")
            if (
                not sep
                or prefix != self.vault_id
                or self.read(path).source.version != source.version
            ):
                raise PersonalOSError("personal_os_source_conflict")
        if len(package.model_dump_json().encode()) > _LIMIT:
            raise PersonalOSError("personal_os_package_too_large")
        return package

    def preview(self, payload: Mapping[str, Any]) -> PersonalOSPatch:
        if len(self._patches) >= 256:
            raise PersonalOSError("personal_os_pending_capacity")
        if len(json.dumps(payload).encode()) > _LIMIT:
            raise PersonalOSError("personal_os_package_too_large")
        result = WorkResultV1.model_validate(payload)
        current = self.read(result.target_note)
        if (
            current.source.source_id != result.source.source_id
            or current.source.version != result.source.version
        ):
            raise PersonalOSError("personal_os_source_conflict")
        rule = self.rules[result.target_note]
        if result.section != rule.section or not re.fullmatch(r"[\w -]{1,200}", rule.section):
            raise PersonalOSError("personal_os_section_denied")
        text = current.content
        after = replace_section(text, result.section, result.replacement)
        patch = PersonalOSPatch(
            result.request_id,
            current.source,
            result.target_note,
            text.encode(),
            after.encode(),
            "".join(
                difflib.unified_diff(
                    text.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=result.target_note,
                    tofile=result.target_note,
                )
            ),
            (
                ("Section", result.section),
                ("Outcome", result.outcome),
                ("Kết quả — chưa kiểm chứng", result.deliverable),
                ("Bằng chứng Work — chưa kiểm chứng", "\n".join(result.evidence)),
                ("Nghiệm thu Work — chưa kiểm chứng", "\n".join(result.acceptance)),
                ("Giả định", result.assumptions),
                ("Bước tiếp theo", result.next_action),
            ),
        )
        if len(patch.after) > _LIMIT:
            raise PersonalOSError("personal_os_package_too_large")
        try:
            self.receipts.reserve(result.request_id, _hash(patch.before + b"\x00" + patch.after))
        except sqlite3.IntegrityError:
            raise PersonalOSError("personal_os_replayed") from None
        except sqlite3.Error:
            raise PersonalOSError("personal_os_receipt_unavailable") from None
        self._patches[result.request_id] = patch
        return patch

    def reject(self, request_id: str) -> None:
        # Drop payload even if the journal is unavailable. The reserved identity
        # remains durable; compare-and-set must never downgrade a claimed write.
        self._patches.pop(request_id, None)
        try:
            self.receipts.transition(request_id, "prepared", "rejected")
        except (sqlite3.Error, ValueError):
            raise PersonalOSError("personal_os_receipt_unavailable") from None

    @staticmethod
    def _write_new(fd: int, name: str, data: bytes) -> None:
        handle = os.open(
            name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd
        )
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

    def apply_approved(self, request_id: str) -> str:
        """Internal executor: called only by the existing Knowledge approval boundary."""
        patch = self._patches.pop(request_id, None)
        if patch is None:
            raise PersonalOSError("personal_os_pending_unavailable")
        # Durable claim precedes all file effects. Any failure is terminal/no retry.
        prewrite_conflict = False
        try:
            self.receipts.transition(request_id, "prepared", "claimed")
            with self._parent(patch.target) as (fd, leaf):
                if self._read(fd, leaf) != patch.before:
                    self.receipts.transition(request_id, "claimed", "failed")
                    prewrite_conflict = True
                    raise PersonalOSError("personal_os_source_conflict")
                recovery = f".personal-os-{request_id}.before"
                temporary = f".personal-os-{request_id}.pending"
                self._write_new(fd, recovery, patch.before)
                self._write_new(fd, temporary, patch.after)
                os.fsync(fd)
                if self._read(fd, leaf) != patch.before:
                    raise PersonalOSError("personal_os_source_conflict")
                with self._parent(patch.target) as (current_fd, _):
                    current_info, bound_info = os.fstat(current_fd), os.fstat(fd)
                    if (current_info.st_dev, current_info.st_ino) != (
                        bound_info.st_dev,
                        bound_info.st_ino,
                    ):
                        raise PersonalOSError("personal_os_source_conflict")
                os.replace(temporary, leaf, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
                if self._read(fd, leaf) != patch.after:
                    raise PersonalOSError("personal_os_readback_failed")
            if self.read(patch.target).source.version != _hash(patch.after):
                raise PersonalOSError("personal_os_readback_failed")
            self.receipts.transition(request_id, "claimed", "applied")
            return "APPLIED"
        except (OSError, ValueError, sqlite3.Error):
            if prewrite_conflict:
                raise PersonalOSError("personal_os_source_conflict") from None
            # A claimed receipt projects needs_review, including journal completion failure.
            raise PersonalOSError("personal_os_apply_needs_review") from None

    def backup_verified(
        self, output: Path, workflow: Mapping[str, Any], passphrase: str
    ) -> dict[str, Any]:
        """Explicit backup workflow, never called on import or runtime bootstrap."""
        import tempfile

        journal = self.receipts.snapshot()
        if any(
            state in {"prepared", "claimed"} for _, state in self.receipts.rows(journal).values()
        ):
            raise PersonalOSError("backup_requires_resolved_receipts")
        archive = self.recovery_archive(workflow, passphrase)
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(archive)
            stream.flush()
            os.fsync(stream.fileno())
        with tempfile.TemporaryDirectory(prefix="personal-os-verify-") as temporary:
            clone = self.restore_temporary_clone(
                output.read_bytes(), passphrase, Path(temporary).resolve() / "clone", journal
            )
            target = next(iter(self.rules))
            if clone.read(target).source.version != self.read(target).source.version:
                raise PersonalOSError("backup_readback_conflict")
        return {
            "status": "BACKUP_VERIFIED",
            "archive_sha256": _hash(archive),
            "temporary_restore_verified": True,
            "production_restore": False,
        }

    def recovery_archive(self, workflow: Mapping[str, Any], passphrase: str) -> bytes:
        """One-note backup under an operator-provided single-writer window.

        Includes recovery siblings and consistent journal, not credentials or
        raw n8n execution history. Never restores the running service.
        """
        import base64
        from src.services.backup_archive import canonical_json, encrypt

        if len(self.rules) != 1:
            raise PersonalOSError("personal_os_backup_scope_invalid")
        target = next(iter(self.rules))
        journal = self.receipts.snapshot()
        rows = self.receipts.rows(journal)
        snapshot = self.read(target)
        files = {target: base64.b64encode(snapshot.content.encode()).decode()}
        with self._parent(target) as (fd, _):
            for name in os.listdir(fd):
                match = re.fullmatch(r"\.personal-os-([0-9a-f]{32})\.(before|pending)", name)
                if match:
                    if match[1] not in rows:
                        raise PersonalOSError("personal_os_recovery_orphan")
                    path = str(PurePosixPath(target).parent / name)
                    files[path] = base64.b64encode(self._read(fd, name)).decode()
        if (
            self.read(target).source.version != snapshot.source.version
            or self.receipts.rows(self.receipts.snapshot()) != rows
        ):
            raise PersonalOSError("personal_os_backup_conflict")
        rule = self.rules[target]
        payload = {
            "schema_version": "personal_os.recovery.v1",
            "original_root": str(self.root),
            "vault_id": self.vault_id,
            "target": target,
            "section": rule.section,
            "classification": rule.classification,
            "files": files,
            "journal": base64.b64encode(journal).decode(),
            "workflow": dict(workflow),
        }
        return encrypt(canonical_json(payload), passphrase)

    @staticmethod
    def restore_temporary_clone(
        archive: bytes, passphrase: str, destination: Path, current_journal: bytes
    ) -> "PersonalOSService":
        """Restore only into a new OS-temporary clone, retaining consumed IDs.

        No production restore API; operator recovery still needs independent
        approval, rollback snapshot and single-writer verification.
        """
        import base64
        import tempfile
        from src.services.backup_archive import canonical_json, decrypt, strict_json

        allowed_roots = (Path(tempfile.gettempdir()).resolve(), Path("/private/tmp"))
        parent = destination.parent.resolve(strict=True)
        if (
            destination.exists()
            or destination.is_symlink()
            or destination != parent / destination.name
            or not any(parent == r or r in parent.parents for r in allowed_roots)
        ):
            raise PersonalOSError("personal_os_restore_requires_new_temporary_clone")
        payload = strict_json(decrypt(archive, passphrase))
        if (
            not isinstance(payload, dict)
            or set(payload)
            != {
                "schema_version",
                "original_root",
                "vault_id",
                "target",
                "section",
                "classification",
                "files",
                "journal",
                "workflow",
            }
            or payload["schema_version"] != "personal_os.recovery.v1"
        ):
            raise PersonalOSError("personal_os_archive_invalid")
        target = payload["target"]
        target_parts = PurePosixPath(target).parts
        if (
            not target_parts
            or target != "/".join(target_parts)
            or target.startswith("/")
            or any(x.startswith(".") for x in target_parts)
            or not target.endswith(".md")
        ):
            raise PersonalOSError("personal_os_archive_invalid")
        merged = PersonalOSReceiptRepository.recovery_image(
            base64.b64decode(payload["journal"], validate=True), current_journal
        )
        rows = PersonalOSReceiptRepository.rows(merged)
        decoded = {}
        if target not in payload["files"] or len(payload["files"]) > 2049:
            raise PersonalOSError("personal_os_archive_invalid")
        for name, encoded in payload["files"].items():
            path = PurePosixPath(name)
            match = re.fullmatch(r"\.personal-os-([0-9a-f]{32})\.(before|pending)", path.name)
            if name != target and not (
                match
                and match[1] in rows
                and path.parent == PurePosixPath(target).parent
                and name == str(path)
            ):
                raise PersonalOSError("personal_os_archive_invalid")
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) > _LIMIT:
                raise PersonalOSError("personal_os_archive_invalid")
            raw.decode("utf-8")
            decoded[name] = raw
        destination.mkdir(mode=0o700)
        for name, data in decoded.items():
            p = destination / "vault" / name
            p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with p.open("xb") as f:
                os.chmod(p, 0o600)
                f.write(data)
        for name, data in {
            "receipts.sqlite": merged,
            "workflow.json": canonical_json(payload["workflow"]),
            "original-binding.json": canonical_json(
                {
                    "vault_root": payload["original_root"],
                    "vault_id": payload["vault_id"],
                    "rule": {
                        "path": target,
                        "section": payload["section"],
                        "classification": payload["classification"],
                    },
                }
            ),
        }.items():
            with (destination / name).open("xb") as f:
                os.chmod(destination / name, 0o600)
                f.write(data)
        clone = PersonalOSService(
            destination / "vault",
            payload["vault_id"],
            {target: PersonalOSNoteRule(payload["section"], payload["classification"])},
            PersonalOSReceiptRepository(destination / "receipts.sqlite"),
        )
        if clone.read(target).content.encode() != decoded[target]:
            raise PersonalOSError("personal_os_restore_readback_failed")
        return clone
