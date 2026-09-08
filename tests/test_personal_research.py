from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from src.core.context_exchange import ContextDataClass
from src.memory.store import DataStore
from src.services.managed_markdown import VaultHealthScanner
from src.services.notes import NotesService
from src.services.personal_research import PersonalResearchService
from src.services.remote_knowledge_storage import (
    RemoteKnowledgeStorageError,
    RemoteKnowledgeStorageService,
)


def _execution(identity: str) -> dict:
    body = {
        "schema_version": "personal_research_result.v1",
        "summary": "Synthetic summary",
        "claims": ["Synthetic claim"],
        "sources": ["https://example.com/source"],
    }
    digest = hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "execution_id": identity,
        "workflow": "personal_research",
        "state": "completed",
        "specialist_id": "public_research",
        "execution_channel": "public_research",
        "result": {
            **body,
            "provenance": {
                "request_id": identity,
                "specialist_id": "public_research",
                "channel": "public_research",
                "result_sha256": digest,
            },
        },
        "failure_code": None,
    }


class Boundary:
    def __init__(self, identity: str) -> None:
        self.execution = _execution(identity)
        self.calls = 0

    async def submit_personal_research(self, **values):
        self.calls += 1
        assert set(values) == {"request_id", "topic", "data_class"}
        return self.execution

    async def get(self, identity: str):
        assert identity == self.execution["execution_id"]
        return self.execution


def _services(tmp_path: Path, identity: str):
    store = DataStore(tmp_path / "data")
    store.initialize()
    notes = NotesService(store, tmp_path / "notes")
    boundary = Boundary(identity)
    knowledge = RemoteKnowledgeStorageService(
        notes, VaultHealthScanner(store, tmp_path / "notes"), boundary.get
    )
    return store, boundary, knowledge, PersonalResearchService(boundary, knowledge)


@pytest.mark.asyncio
async def test_validated_result_creates_one_proposal_reject_writes_nothing(tmp_path: Path) -> None:
    identity = "e" * 32
    store, boundary, knowledge, service = _services(tmp_path, identity)
    staged = await service.submit(
        request_id=identity, topic="Synthetic", data_class=ContextDataClass.PUBLIC
    )
    assert boundary.calls == 1
    assert len(knowledge.pending(staged["proposal"]["session_id"])) == 1
    with pytest.raises(RemoteKnowledgeStorageError, match="specialist_result_proposal_exists"):
        await service.submit(
            request_id=identity, topic="Synthetic", data_class=ContextDataClass.PUBLIC
        )
    knowledge.reject(
        session_id=staged["proposal"]["session_id"],
        action_id=staged["proposal"]["pending_approval"]["id"],
    )
    assert store.list_notes() == []


@pytest.mark.asyncio
async def test_approve_once_writes_exactly_one_knowledge_item(tmp_path: Path) -> None:
    identity = "f" * 32
    store, _, knowledge, service = _services(tmp_path, identity)
    staged = await service.submit(
        request_id=identity, topic="Synthetic", data_class=ContextDataClass.PUBLIC
    )
    session_id = staged["proposal"]["session_id"]
    action_id = staged["proposal"]["pending_approval"]["id"]
    await knowledge.approve(session_id=session_id, action_id=action_id, always_allow=False)
    assert len(store.list_notes()) == 1
    with pytest.raises(RemoteKnowledgeStorageError):
        await knowledge.approve(session_id=session_id, action_id=action_id, always_allow=False)
    assert len(store.list_notes()) == 1


@pytest.mark.asyncio
async def test_provenance_or_nonterminal_result_cannot_create_proposal(tmp_path: Path) -> None:
    identity = "1" * 32
    store, boundary, _, service = _services(tmp_path, identity)
    boundary.execution["result"]["provenance"]["specialist_id"] = "forged"
    with pytest.raises(RemoteKnowledgeStorageError, match="specialist_result_provenance_invalid"):
        await service.submit(
            request_id=identity, topic="Synthetic", data_class=ContextDataClass.PUBLIC
        )
    assert store.list_notes() == []
