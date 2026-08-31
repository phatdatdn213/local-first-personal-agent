"""Stable source markers for Todo proposals derived from Mentor results."""

from __future__ import annotations

import re

MENTOR_TODO_SOURCE_PREFIX = "mentor_todo.v1."
_SOURCE_LINE = re.compile(r"\ANguồn Mentor: (mentor_todo\.v1\.[0-9a-f]{64})\n")


def mentor_todo_identity_from_description(description: object) -> str | None:
    """Return the exact code-owned identity only when its marker is well formed."""

    if not isinstance(description, str):
        return None
    match = _SOURCE_LINE.match(description)
    return match.group(1) if match is not None else None
