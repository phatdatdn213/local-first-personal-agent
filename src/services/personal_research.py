"""Assistant-owned reception of Orchestrator personal-research results."""

from __future__ import annotations

import re
from typing import Any, Protocol

from src.core.context_exchange import ContextDataClass
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageService

_ID = re.compile(r"^[0-9a-f]{32}$")


class PersonalResearchServiceError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class PersonalResearchBoundary(Protocol):
    async def submit_personal_research(
        self, *, request_id: str, topic: str, data_class: str
    ) -> dict[str, Any]: ...


class PersonalResearchService:
    """Delegate once via Orchestrator, then stage one Knowledge proposal."""

    def __init__(
        self,
        boundary: PersonalResearchBoundary,
        knowledge: RemoteKnowledgeStorageService,
    ) -> None:
        self._boundary = boundary
        self._knowledge = knowledge

    async def submit(
        self,
        *,
        request_id: str,
        topic: str,
        data_class: ContextDataClass,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if not _ID.fullmatch(request_id) or not isinstance(data_class, ContextDataClass):
            raise PersonalResearchServiceError("personal_research_request_invalid")
        execution = await self._boundary.submit_personal_research(
            request_id=request_id,
            topic=topic,
            data_class=data_class.value,
        )
        if not isinstance(execution, dict) or execution.get("execution_id") != request_id:
            raise PersonalResearchServiceError("personal_research_boundary_invalid")
        state = execution.get("state")
        if state in {"needs_review", "failed"}:
            return {"execution": execution, "proposal": None}
        if state != "completed" or execution.get("workflow") != "personal_research":
            raise PersonalResearchServiceError("personal_research_terminal_invalid")
        proposal_session, result = await self._knowledge.stage_specialist(
            request_id, session_id=session_id
        )
        approvals = list(result.pending_approvals)
        if len(approvals) != 1:
            raise PersonalResearchServiceError("personal_research_proposal_invalid")
        return {
            "execution": execution,
            "proposal": {"session_id": proposal_session, "pending_approval": approvals[0]},
        }


__all__ = ["PersonalResearchBoundary", "PersonalResearchService", "PersonalResearchServiceError"]
