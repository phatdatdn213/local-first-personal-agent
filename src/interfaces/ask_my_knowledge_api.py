"""Private HTTP projection for qualified Local Ask My Knowledge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from src.core.knowledge_search import KnowledgeSearchMode
from src.integrations.orchestrator_cloud import OrchestratorCloudBridgeError
from src.services.ask_my_knowledge import (
    MAX_ASK_KNOWLEDGE_QUESTION_CHARS,
    AskMyKnowledgeError,
    AskMyKnowledgeService,
)


class AskMyKnowledgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_ASK_KNOWLEDGE_QUESTION_CHARS)
    mode: KnowledgeSearchMode = KnowledgeSearchMode.LITERAL


class AskMyKnowledgeStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    workflow: Literal["knowledge_answer"]
    execution_channel: Literal["local"]
    provider: Literal["ollama_local_knowledge_answer"] = "ollama_local_knowledge_answer"
    model: Literal["qwen2.5:3b-instruct"]
    reason_code: str | None = None


class AskMyKnowledgeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["ask_my_knowledge_response.v1"]
    status: Literal["answered", "no_context"]
    execution_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    answer: str | None
    claims: list[dict[str, Any]]
    source_references: list[str]
    sources: list[dict[str, Any]]
    limitations: list[str]
    search: dict[str, Any]


def _http_error(error: BaseException) -> HTTPException:
    code = getattr(error, "code", "ask_my_knowledge_failed")
    if code == "local_knowledge_answer_not_qualified":
        return HTTPException(
            status_code=503,
            detail="Ask My Knowledge chưa đạt live qualification nên Answer mode đang tắt.",
        )
    if code in {
        "knowledge_answer_request_invalid",
        "knowledge_answer_context_empty",
        "knowledge_answer_request_identity_invalid",
    }:
        return HTTPException(status_code=422, detail="Câu hỏi local không hợp lệ.")
    if code in {
        "orchestrator_bridge_unavailable",
        "orchestrator_bridge_closed",
        "cloud_bridge_runtime_unavailable",
        "ollama_unavailable",
        "ollama_model_not_found",
    }:
        return HTTPException(
            status_code=503,
            detail="Orchestrator hoặc mô hình local chưa sẵn sàng.",
        )
    if code == "orchestrator_bridge_timeout":
        return HTTPException(
            status_code=504,
            detail="Mô hình local phản hồi quá chậm; không retry hoặc fallback.",
        )
    return HTTPException(
        status_code=502,
        detail="Câu trả lời local không đạt contract hoặc citation binding.",
    )


def create_ask_my_knowledge_router(
    *,
    get_service: Callable[[], AskMyKnowledgeService],
    verify_knowledge_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/ask-my-knowledge",
        tags=["local-knowledge"],
        dependencies=[Depends(verify_knowledge_access)],
    )

    @router.get("/status", response_model=AskMyKnowledgeStatusResponse)
    async def status(response: Response) -> AskMyKnowledgeStatusResponse:
        response.headers["Cache-Control"] = "no-store"
        try:
            return AskMyKnowledgeStatusResponse(**(await get_service().status()))
        except (AskMyKnowledgeError, OrchestratorCloudBridgeError) as error:
            raise _http_error(error) from None

    @router.post("/answers", response_model=AskMyKnowledgeResponse)
    async def answer(body: AskMyKnowledgeRequest) -> AskMyKnowledgeResponse:
        try:
            value = await get_service().answer(body.question, mode=body.mode)
        except (AskMyKnowledgeError, OrchestratorCloudBridgeError) as error:
            raise _http_error(error) from None
        return AskMyKnowledgeResponse(**value)

    return router


__all__ = [
    "AskMyKnowledgeRequest",
    "AskMyKnowledgeResponse",
    "AskMyKnowledgeStatusResponse",
    "create_ask_my_knowledge_router",
]
