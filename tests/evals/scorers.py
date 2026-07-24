"""Deterministic scorers for offline answer contracts."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FactScore:
    """Literal fact-presence result; this is not a semantic quality score."""

    passed: bool
    missing_required: tuple[str, ...]
    present_forbidden: tuple[str, ...]


def score_answer_facts(
    answer: str,
    *,
    required: tuple[str, ...] = (),
    forbidden: tuple[str, ...] = (),
) -> FactScore:
    """Check required/forbidden literal sentinels without invoking a model."""

    normalized = answer.casefold()
    missing = tuple(fact for fact in required if fact.casefold() not in normalized)
    present = tuple(fact for fact in forbidden if fact.casefold() in normalized)
    return FactScore(
        passed=not missing and not present,
        missing_required=missing,
        present_forbidden=present,
    )


def assert_answer_facts(
    answer: str,
    *,
    required: tuple[str, ...] = (),
    forbidden: tuple[str, ...] = (),
) -> None:
    score = score_answer_facts(answer, required=required, forbidden=forbidden)
    assert score.passed, (
        "answer fact contract failed: "
        f"missing_required={score.missing_required}, "
        f"present_forbidden={score.present_forbidden}"
    )
