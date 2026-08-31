"""Bounded local retrieval-to-answer coordinator with no tool authority."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from collections.abc import Callable, Mapping
from typing import Any

from src.core.knowledge_search import (
    KnowledgeSearchInputError,
    KnowledgeSearchItem,
    KnowledgeSearchMode,
    KnowledgeSearchStatus,
)
from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridge,
    OrchestratorCloudBridgeError,
)
from src.services.knowledge_search import KnowledgeSearchService

MAX_ASK_KNOWLEDGE_SOURCES = 6
MAX_ASK_KNOWLEDGE_CONTEXT_BYTES = 8 * 1024
MAX_ASK_KNOWLEDGE_QUESTION_CHARS = 256

_SAFE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,99}$")
_CLAIM_ID_PATTERN = re.compile(r"^c(?:[1-9]|1[0-2])$")
_SOURCE_ID_PATTERN = re.compile(r"^k[1-6]$")


class AskMyKnowledgeError(RuntimeError):
    """Stable service error that never includes retrieved or generated text."""

    def __init__(self, code: str) -> None:
        if not isinstance(code, str) or not _SAFE_CODE_PATTERN.fullmatch(code):
            code = "ask_my_knowledge_failed"
        super().__init__(code)
        self.code = code


def _bounded_text(value: object, *, maximum_bytes: int) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value.encode("utf-8")) <= maximum_bytes
        and all(character in "\n\t" or ord(character) >= 32 for character in value)
    )


class AskMyKnowledgeService:
    """Serialize search then inference and join citations to code-owned sources."""

    def __init__(
        self,
        search_service: KnowledgeSearchService,
        bridge: OrchestratorCloudBridge,
        *,
        workflow_lock: asyncio.Lock | None = None,
        model_lock: asyncio.Lock | None = None,
        request_id_factory: Callable[[], str] | None = None,
    ) -> None:
        if not isinstance(search_service, KnowledgeSearchService):
            raise TypeError("search_service must be KnowledgeSearchService")
        self._search = search_service
        self._bridge = bridge
        self._workflow_lock = workflow_lock or asyncio.Lock()
        self._model_lock = model_lock or search_service.local_model_lock
        self._request_id_factory = request_id_factory or (lambda: secrets.token_hex(16))

    async def status(self) -> dict[str, Any]:
        value = await self._bridge.status()
        workflows = value.get("local_workflows")
        enabled = isinstance(workflows, list) and "knowledge_answer" in workflows
        return {
            "enabled": enabled,
            "workflow": "knowledge_answer",
            "execution_channel": "local",
            "model": "qwen2.5:3b-instruct",
            "reason_code": None if enabled else "local_knowledge_answer_not_qualified",
        }

    async def answer(
        self,
        question: str,
        *,
        mode: KnowledgeSearchMode | str = KnowledgeSearchMode.LITERAL,
    ) -> dict[str, Any]:
        normalized = self._validated_question(question)
        async with self._workflow_lock:
            status = await self.status()
            if status["enabled"] is not True:
                raise AskMyKnowledgeError("local_knowledge_answer_not_qualified")
            try:
                search = await self._search.search(
                    normalized,
                    mode=mode,
                    max_results=MAX_ASK_KNOWLEDGE_SOURCES,
                )
            except KnowledgeSearchInputError:
                raise AskMyKnowledgeError("knowledge_answer_request_invalid") from None
            search_mapping = {
                "mode": search.mode.value,
                "status": search.status.value,
                "lanes": {name: lane.to_mapping() for name, lane in search.lanes.items()},
                "truncated": search.truncated,
            }
            if search.status is KnowledgeSearchStatus.FAILED or not search.items:
                return {
                    "schema_version": "ask_my_knowledge_response.v1",
                    "status": "no_context",
                    "execution_id": None,
                    "answer": None,
                    "claims": [],
                    "source_references": [],
                    "sources": [],
                    "limitations": [
                        "Không tìm thấy context local phù hợp; không gọi model để suy đoán."
                    ],
                    "search": search_mapping,
                }
            context, source_metadata = self._context_pack(search.items)
            request_id = self._request_id_factory()
            if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
                raise AskMyKnowledgeError("knowledge_answer_request_identity_invalid")
            try:
                async with self._model_lock:
                    execution = await self._bridge.execute_knowledge_answer(
                        client_request_id=request_id,
                        question=normalized,
                        context_sources=context,
                    )
            except OrchestratorCloudBridgeError:
                raise
            return self._answer_mapping(execution, search_mapping, source_metadata)

    @staticmethod
    def _validated_question(value: object) -> str:
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > MAX_ASK_KNOWLEDGE_QUESTION_CHARS
            or "\x00" in value
            or "\n" in value
            or "\r" in value
        ):
            raise AskMyKnowledgeError("knowledge_answer_request_invalid")
        return value.strip()

    @staticmethod
    def _context_pack(
        items: tuple[KnowledgeSearchItem, ...],
    ) -> tuple[list[dict[str, str]], dict[str, dict[str, Any]]]:
        context: list[dict[str, str]] = []
        metadata: dict[str, dict[str, Any]] = {}
        used_bytes = 0
        for item in items[:MAX_ASK_KNOWLEDGE_SOURCES]:
            source_id = f"k{len(context) + 1}"
            candidate = {"source_id": source_id, "content": item.excerpt}
            candidate_bytes = len(
                json.dumps(
                    candidate,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            )
            if used_bytes + candidate_bytes > MAX_ASK_KNOWLEDGE_CONTEXT_BYTES:
                break
            context.append(candidate)
            metadata[source_id] = {
                "source_id": source_id,
                "source": item.source.value,
                "source_label": item.source_label,
                "match_type": item.match_type.value,
                "title": item.title,
                "reference": item.reference,
            }
            used_bytes += candidate_bytes
        if not context:
            raise AskMyKnowledgeError("knowledge_answer_context_empty")
        return context, metadata

    @classmethod
    def _answer_mapping(
        cls,
        execution: Mapping[str, Any],
        search: Mapping[str, Any],
        source_metadata: Mapping[str, Mapping[str, Any]],
    ) -> dict[str, Any]:
        if (
            not isinstance(execution, Mapping)
            or execution.get("state") != "completed"
            or execution.get("execution_mode") != "api"
            or execution.get("execution_channel") != "local"
            or execution.get("workflow") != "knowledge_answer"
            or execution.get("requested_action") != "draft"
            or execution.get("failure_reason") is not None
        ):
            raise AskMyKnowledgeError("knowledge_answer_execution_failed")
        execution_id = execution.get("execution_id")
        result = execution.get("result")
        if (
            not isinstance(execution_id, str)
            or re.fullmatch(r"[0-9a-f]{32}", execution_id) is None
            or not isinstance(result, Mapping)
            or set(result)
            != {
                "schema_version",
                "answer",
                "claims",
                "source_references",
                "limitations",
            }
            or result.get("schema_version") != "knowledge_answer_result.v1"
            or not _bounded_text(result.get("answer"), maximum_bytes=12_000)
        ):
            raise AskMyKnowledgeError("knowledge_answer_result_invalid")
        raw_claims = result.get("claims")
        raw_references = result.get("source_references")
        limitations = result.get("limitations")
        if (
            not isinstance(raw_claims, list)
            or not 1 <= len(raw_claims) <= 12
            or not isinstance(raw_references, list)
            or not 1 <= len(raw_references) <= MAX_ASK_KNOWLEDGE_SOURCES
            or len(set(raw_references)) != len(raw_references)
            or any(
                not isinstance(item, str)
                or not _SOURCE_ID_PATTERN.fullmatch(item)
                or item not in source_metadata
                for item in raw_references
            )
            or raw_references != sorted(raw_references, key=lambda item: int(item[1:]))
            or not isinstance(limitations, list)
            or len(limitations) > 6
            or any(not _bounded_text(item, maximum_bytes=600) for item in limitations)
        ):
            raise AskMyKnowledgeError("knowledge_answer_result_invalid")
        claims: list[dict[str, Any]] = []
        used: set[str] = set()
        for index, raw_claim in enumerate(raw_claims, start=1):
            if (
                not isinstance(raw_claim, Mapping)
                or set(raw_claim) != {"claim_id", "text", "source_references"}
                or raw_claim.get("claim_id") != f"c{index}"
                or not _CLAIM_ID_PATTERN.fullmatch(str(raw_claim.get("claim_id", "")))
                or not _bounded_text(raw_claim.get("text"), maximum_bytes=2_000)
            ):
                raise AskMyKnowledgeError("knowledge_answer_result_invalid")
            references = raw_claim.get("source_references")
            if (
                not isinstance(references, list)
                or not 1 <= len(references) <= MAX_ASK_KNOWLEDGE_SOURCES
                or len(set(references)) != len(references)
                or any(item not in source_metadata for item in references)
            ):
                raise AskMyKnowledgeError("knowledge_answer_source_reference_invalid")
            used.update(references)
            claims.append(
                {
                    "claim_id": raw_claim["claim_id"],
                    "text": raw_claim["text"],
                    "source_references": list(references),
                }
            )
        if used != set(raw_references):
            raise AskMyKnowledgeError("knowledge_answer_source_reference_invalid")
        return {
            "schema_version": "ask_my_knowledge_response.v1",
            "status": "answered",
            "execution_id": execution_id,
            "answer": result["answer"],
            "claims": claims,
            "source_references": list(raw_references),
            "sources": [dict(source_metadata[item]) for item in raw_references],
            "limitations": list(limitations),
            "search": dict(search),
        }


__all__ = [
    "MAX_ASK_KNOWLEDGE_CONTEXT_BYTES",
    "MAX_ASK_KNOWLEDGE_QUESTION_CHARS",
    "MAX_ASK_KNOWLEDGE_SOURCES",
    "AskMyKnowledgeError",
    "AskMyKnowledgeService",
]
