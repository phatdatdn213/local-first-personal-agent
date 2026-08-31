"""Code-owned contracts for bounded local knowledge search."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

DEFAULT_KNOWLEDGE_RESULTS = 20
MAX_KNOWLEDGE_RESULTS = 30
MAX_KNOWLEDGE_EXCERPT_CHARS = 360
MAX_KNOWLEDGE_TITLE_CHARS = 180


class KnowledgeSearchMode(StrEnum):
    LITERAL = "literal"
    SEMANTIC_MEMORY = "semantic_memory"
    COMBINED = "combined"


class KnowledgeSearchStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class KnowledgeLaneStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    NOT_REQUESTED = "not_requested"


class KnowledgeSource(StrEnum):
    NOTE = "note"
    AGENT_RESEARCH_NOTE = "agent_research_note"
    LONG_TERM_MEMORY = "long_term_memory"
    ALLOWED_FILE = "allowed_file"


class KnowledgeMatchType(StrEnum):
    LITERAL = "literal"
    SEMANTIC = "semantic"


class KnowledgeSearchInputError(ValueError):
    """The public search request is outside the fixed local limits."""


@dataclass(frozen=True)
class KnowledgeSearchItem:
    source: KnowledgeSource
    source_label: str
    match_type: KnowledgeMatchType
    title: str
    excerpt: str
    reference: str
    score: float | None = None

    def to_mapping(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "source": self.source.value,
            "source_label": self.source_label,
            "match_type": self.match_type.value,
            "title": self.title,
            "excerpt": self.excerpt,
            "reference": self.reference,
        }
        if self.score is not None:
            value["score"] = self.score
        return value


@dataclass(frozen=True)
class KnowledgeLaneResult:
    status: KnowledgeLaneStatus
    result_count: int
    error_code: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "result_count": self.result_count,
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class KnowledgeSearchResult:
    mode: KnowledgeSearchMode
    status: KnowledgeSearchStatus
    items: tuple[KnowledgeSearchItem, ...]
    lanes: dict[str, KnowledgeLaneResult]
    truncated: bool

    def to_mapping(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "status": self.status.value,
            "items": [item.to_mapping() for item in self.items],
            "lanes": {name: lane.to_mapping() for name, lane in self.lanes.items()},
            "truncated": self.truncated,
        }


def knowledge_source_label(source: KnowledgeSource) -> str:
    return {
        KnowledgeSource.NOTE: "Ghi chú local",
        KnowledgeSource.AGENT_RESEARCH_NOTE: "Nghiên cứu do Agent quản lý",
        KnowledgeSource.LONG_TERM_MEMORY: "Ký ức dài hạn",
        KnowledgeSource.ALLOWED_FILE: "File thuộc allowlist",
    }[source]


def clean_knowledge_text(value: object, *, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


__all__ = [
    "DEFAULT_KNOWLEDGE_RESULTS",
    "MAX_KNOWLEDGE_EXCERPT_CHARS",
    "MAX_KNOWLEDGE_RESULTS",
    "MAX_KNOWLEDGE_TITLE_CHARS",
    "KnowledgeLaneResult",
    "KnowledgeLaneStatus",
    "KnowledgeMatchType",
    "KnowledgeSearchInputError",
    "KnowledgeSearchItem",
    "KnowledgeSearchMode",
    "KnowledgeSearchResult",
    "KnowledgeSearchStatus",
    "KnowledgeSource",
    "clean_knowledge_text",
    "knowledge_source_label",
]
