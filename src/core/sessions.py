"""Bounded in-process conversation sessions for the single local user."""

from __future__ import annotations

import asyncio
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass
from time import monotonic
from typing import AsyncIterator

from src.core.agent import Agent
from src.core.observability import session_reference


class SessionNotFoundError(LookupError):
    pass


class SessionCapacityError(RuntimeError):
    pass


@dataclass
class SessionRecord:
    session_id: str
    agent: Agent
    created_at: float
    last_used_at: float
    active_leases: int = 0
    delete_requested: bool = False


@dataclass(frozen=True)
class SessionLease:
    session_id: str
    agent: Agent


class SessionManager:
    def __init__(
        self,
        root_agent: Agent,
        *,
        max_count: int,
        ttl_seconds: float,
    ) -> None:
        if max_count < 1:
            raise ValueError("max_count phải lớn hơn 0")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds phải lớn hơn 0")
        self._root_agent = root_agent
        self._max_count = max_count
        self._ttl_seconds = ttl_seconds
        self._records: dict[str, SessionRecord] = {}
        self._lock = asyncio.Lock()
        self._closed = False

    @property
    def root_agent(self) -> Agent:
        return self._root_agent

    @property
    def count(self) -> int:
        return len(self._records)

    def _new_session_id(self) -> str:
        while True:
            session_id = secrets.token_urlsafe(24)
            if session_id not in self._records:
                return session_id

    def _expired_ids(self, now: float) -> list[str]:
        return [
            session_id
            for session_id, record in self._records.items()
            if record.active_leases == 0 and now - record.last_used_at >= self._ttl_seconds
        ]

    async def _close_records(self, records: list[SessionRecord]) -> None:
        for record in records:
            await record.agent.close()

    async def _prune_locked(self, now: float) -> list[SessionRecord]:
        expired = self._expired_ids(now)
        return [self._records.pop(session_id) for session_id in expired]

    async def create(self) -> str:
        records_to_close: list[SessionRecord] = []
        async with self._lock:
            if self._closed:
                raise RuntimeError("Session manager đã đóng.")
            now = monotonic()
            records_to_close.extend(await self._prune_locked(now))
            if len(self._records) >= self._max_count:
                candidates = [
                    record
                    for record in self._records.values()
                    if record.active_leases == 0 and not record.agent.pending_approvals
                ]
                if not candidates:
                    raise SessionCapacityError("Đã đạt giới hạn phiên đang hoạt động.")
                oldest = min(candidates, key=lambda record: record.last_used_at)
                records_to_close.append(self._records.pop(oldest.session_id))

            session_id = self._new_session_id()
            agent = self._root_agent.fork_session(session_reference(session_id))
            self._records[session_id] = SessionRecord(
                session_id=session_id,
                agent=agent,
                created_at=now,
                last_used_at=now,
            )
        await self._close_records(records_to_close)
        return session_id

    async def _acquire(self, session_id: str) -> SessionRecord:
        records_to_close: list[SessionRecord] = []
        async with self._lock:
            if self._closed or not session_id or len(session_id) > 128:
                raise SessionNotFoundError("Phiên không tồn tại hoặc đã hết hạn.")
            now = monotonic()
            records_to_close.extend(await self._prune_locked(now))
            record = self._records.get(session_id)
            if record is None or record.delete_requested:
                missing = True
            else:
                missing = False
                record.active_leases += 1
                record.last_used_at = now
        await self._close_records(records_to_close)
        if missing or record is None:
            raise SessionNotFoundError("Phiên không tồn tại hoặc đã hết hạn.")
        return record

    async def _release(self, session_id: str) -> None:
        record_to_close: SessionRecord | None = None
        async with self._lock:
            record = self._records.get(session_id)
            if record is not None:
                record.active_leases = max(0, record.active_leases - 1)
                if record.active_leases == 0 and record.delete_requested:
                    record_to_close = self._records.pop(session_id)
                else:
                    record.last_used_at = monotonic()
        if record_to_close is not None:
            await record_to_close.agent.close()

    @asynccontextmanager
    async def lease(self, session_id: str) -> AsyncIterator[SessionLease]:
        record = await self._acquire(session_id)
        try:
            yield SessionLease(session_id=record.session_id, agent=record.agent)
        finally:
            await self._release(record.session_id)

    async def delete(self, session_id: str) -> bool:
        async with self._lock:
            record = self._records.get(session_id)
            if record is None:
                return False
            if record.active_leases:
                record.delete_requested = True
                return True
            self._records.pop(session_id)
        await record.agent.close()
        return True

    async def close(self) -> None:
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            records = list(self._records.values())
            self._records.clear()
        await self._close_records(records)
        await self._root_agent.close()
