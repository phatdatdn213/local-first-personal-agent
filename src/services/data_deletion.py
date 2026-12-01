"""Approval-once workflow for permanent deletion within one dashboard group."""

from __future__ import annotations

import re
import secrets
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from src.core.approval_presentation import build_data_deletion_presentation
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.memory.repositories.data_deletion import (
    DataDeletionRepository,
    DeletionConflict,
    DeletionGroup,
    DeletionPreview,
)

GROUP_LABELS = {
    DeletionGroup.TODOS: "Công việc",
    DeletionGroup.PROJECTS: "Dự án",
    DeletionGroup.INBOX: "Hộp nhận",
}
BULK_CONFIRMATION = "XÓA TOÀN BỘ"


class DataDeletionError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.status_code = status_code


@dataclass(frozen=True)
class _Pending:
    action_id: str
    group: DeletionGroup
    item_id: int | None
    preview: DeletionPreview
    expires: float

    def public(self) -> dict[str, Any]:
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": build_data_deletion_presentation(
                GROUP_LABELS[self.group],
                self.preview.count,
                None if self.item_id is None else f"#{self.item_id} · {self.preview.label}",
                receipt_id=self.action_id,
                milestones=self.preview.milestones,
                relations=self.preview.relations,
                conversions=self.preview.conversions,
            ).to_public_dict(),
        }


class DataDeletionService:
    ACTION_PREFIX = "data-delete-"

    def __init__(
        self, repository: DataDeletionRepository, create_verified_backup: Callable[[], str]
    ):
        self._repository = repository
        self._backup = create_verified_backup
        self._pending: dict[str, _Pending] = {}
        self._finished: dict[str, float] = {}
        self._lock = RLock()
        self._executing = False

    def _prune(self) -> None:
        now = monotonic()
        self._pending = {key: value for key, value in self._pending.items() if value.expires > now}
        self._finished = {key: value for key, value in self._finished.items() if value > now}

    def owns_session(self, session_id: str) -> bool:
        return session_id.startswith(self.ACTION_PREFIX)

    def owns_action(self, action_id: str) -> bool:
        return action_id.startswith(self.ACTION_PREFIX)

    def page(self, group: DeletionGroup, offset: int) -> dict[str, Any]:
        try:
            rows = self._repository.page(group, offset)
        except (DeletionConflict, sqlite3.Error):
            raise DataDeletionError("Nhóm dữ liệu chưa sẵn sàng.", 409) from None
        return {
            "items": [{"id": row_id, "label": label} for row_id, label in rows[:50]],
            "has_more": len(rows) > 50,
        }

    def recent_receipts(self) -> dict[str, Any]:
        try:
            return {"items": self._repository.recent_receipts()}
        except (DeletionConflict, sqlite3.Error, OSError):
            raise DataDeletionError("Không đọc được lịch sử xóa.", 503) from None

    def _preview(self, group: DeletionGroup, item_id: int | None) -> DeletionPreview:
        try:
            preview = self._repository.preview(group, item_id)
        except (DeletionConflict, sqlite3.Error):
            raise DataDeletionError("Nhóm dữ liệu chưa sẵn sàng.", 409) from None
        if preview.count == 0:
            raise DataDeletionError("Không có mục nào trong phạm vi đã chọn.", 409)
        return preview

    def stage(
        self, group: DeletionGroup, item_id: int | None, confirmation: str | None
    ) -> dict[str, Any]:
        if (item_id is None and confirmation != BULK_CONFIRMATION) or (
            item_id is not None and confirmation is not None
        ):
            raise DataDeletionError("Xác nhận phạm vi xóa không hợp lệ.", 422)
        with self._lock:
            self._prune()
            if len(self._pending) >= 8 or self._executing:
                raise DataDeletionError("Hãy xử lý yêu cầu xóa đang chờ trước.", 409)
            session_id = self.ACTION_PREFIX + secrets.token_urlsafe(24)
            pending = _Pending(
                self.ACTION_PREFIX + uuid.uuid4().hex,
                group,
                item_id,
                self._preview(group, item_id),
                monotonic() + 900,
            )
            self._pending[session_id] = pending
            return {"session_id": session_id, "pending_approval": pending.public()}

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            self._prune()
            pending = self._pending.get(session_id)
            if pending is None:
                if session_id in self._finished:
                    return []
                raise DataDeletionError("Phiên duyệt xóa đã kết thúc hoặc hết hạn.", 404)
            return [pending.public()]

    def _take(self, session_id: str, action_id: str) -> _Pending:
        self._prune()
        pending = self._pending.get(session_id)
        if pending is None or not secrets.compare_digest(pending.action_id, action_id):
            raise DataDeletionError("Đề xuất xóa đã kết thúc hoặc không đúng phiên.", 409)
        if len(self._finished) >= 64:
            del self._finished[next(iter(self._finished))]
        self._finished[session_id] = pending.expires
        return self._pending.pop(session_id)

    @staticmethod
    def _result(message: str) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=message,
            finished=True,
            pending_approvals=(),
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise DataDeletionError("Xóa vĩnh viễn yêu cầu duyệt từng lần.", 403)
        with self._lock:
            if self._executing:
                raise DataDeletionError("Một thao tác xóa khác đang chạy.", 409)
            pending = self._take(session_id, action_id)
            self._executing = True
        try:
            try:
                self._repository.begin_receipt(
                    action_id, pending.group, pending.item_id, pending.preview.count
                )
            except (DeletionConflict, sqlite3.Error, OSError):
                raise DataDeletionError(
                    "Không ghi được biên nhận. Chưa xóa dữ liệu.", 503
                ) from None
            try:
                self._assert_unchanged(pending)
            except DataDeletionError:
                self._mark_not_applied(action_id)
                raise
            try:
                backup = self._backup()
                if re.fullmatch(r"[0-9a-f]{32}", backup) is None:
                    raise ValueError("invalid_backup")
            except Exception:
                self._mark_not_applied(action_id)
                raise DataDeletionError(
                    "Không xác minh được bản sao lưu. Chưa xóa dữ liệu.", 503
                ) from None
            try:
                applied = self._repository.apply(
                    pending.group,
                    pending.item_id,
                    pending.preview.fingerprint,
                    action_id=action_id,
                    backup_id=backup,
                )
            except (DeletionConflict, sqlite3.Error, OSError):
                raise DataDeletionError(
                    "Chưa xác nhận được kết quả. Hãy kiểm tra lịch sử xóa.", 409
                ) from None
            if not applied:
                self._mark_not_applied(action_id)
                raise DataDeletionError("Dữ liệu đã thay đổi. Hãy tạo bản xem trước mới.", 409)
            return self._result(
                f"Đã xóa {pending.preview.count} mục trong {GROUP_LABELS[pending.group]}. "
                f"Mã bản sao lưu: {backup}."
            )
        finally:
            with self._lock:
                self._executing = False

    def _assert_unchanged(self, pending: _Pending) -> None:
        if self._preview(pending.group, pending.item_id).fingerprint != pending.preview.fingerprint:
            raise DataDeletionError("Dữ liệu đã thay đổi. Hãy tạo bản xem trước mới.", 409)

    def _mark_not_applied(self, action_id: str) -> None:
        try:
            self._repository.mark_not_applied(action_id)
        except (DeletionConflict, sqlite3.Error, OSError):
            # A failed receipt update leaves an explicit unconfirmed record.
            pass

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        with self._lock:
            self._take(session_id, action_id)
        return self._result("Đã từ chối đề xuất xóa.")
