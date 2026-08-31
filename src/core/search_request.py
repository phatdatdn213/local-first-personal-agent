"""Narrow parsing for explicit local-search query and scope bindings."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from src.core.file_request import (
    extract_explicit_relative_path,
    has_explicit_relative_path_reference,
    requested_root_indexes,
)

MAX_QUERY_CHARS = 256

_QUERY_KEYWORD = re.compile(r"(?<!\w)query(?!\w)", flags=re.IGNORECASE)
_QUERY_DELIMITERS = frozenset(("`", "'", '"'))
_HORIZONTAL_WHITESPACE = frozenset((" ", "\t"))
_UNQUOTED_TERMINATORS = frozenset((",", ";", "`", "'", '"'))
_OTHER_ARGUMENT_PREFIX = re.compile(
    r"(?:(?:path|root_index|case_sensitive|max_results)\s*=|"
    r"root(?:\s+index)?\s+[0-9])",
    flags=re.IGNORECASE,
)


class ExplicitQueryStatus(str, Enum):
    """Fixed parser result; query text is never used as a diagnostic value."""

    ABSENT = "absent"
    VALID = "valid"
    INVALID = "invalid"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class SearchRequestBinding:
    """Trusted parser output for schema binding without exposing raw query in repr."""

    query_status: ExplicitQueryStatus
    query: str | None = field(default=None, repr=False)
    path: str | None = field(default=None, repr=False)
    has_explicit_path: bool = False
    root_indexes: tuple[int, ...] = ()


def _mask_spans(value: str, spans: tuple[tuple[int, int], ...]) -> str:
    masked = list(value)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    return "".join(masked)


def _valid_query(value: str) -> bool:
    return (
        0 < len(value) <= MAX_QUERY_CHARS
        and bool(value.strip())
        and "\x00" not in value
        and "\r" not in value
        and "\n" not in value
    )


def _skip_horizontal_whitespace(value: str, start: int) -> int:
    cursor = start
    while cursor < len(value) and value[cursor] in _HORIZONTAL_WHITESPACE:
        cursor += 1
    return cursor


def _scan_explicit_queries(
    user_input: str,
) -> tuple[tuple[str | None, ...], tuple[tuple[int, int], ...]]:
    """Scan non-overlapping ``query=...`` and ``query "..."`` expressions.

    This is deliberately a small grammar instead of several independent
    regular expressions. Advancing past a complete quoted value prevents text
    such as ``query="literal query=inside"`` from being counted twice.
    """

    values: list[str | None] = []
    spans: list[tuple[int, int]] = []
    search_from = 0

    while match := _QUERY_KEYWORD.search(user_input, search_from):
        start = match.start()
        cursor = _skip_horizontal_whitespace(user_input, match.end())
        whitespace_after_keyword = cursor > match.end()
        assignment = cursor < len(user_input) and user_input[cursor] == "="
        whitespace_after_assignment = False
        if assignment:
            value_start = cursor + 1
            cursor = _skip_horizontal_whitespace(user_input, value_start)
            whitespace_after_assignment = cursor > value_start
        elif not (
            whitespace_after_keyword
            and cursor < len(user_input)
            and user_input[cursor] in _QUERY_DELIMITERS
        ):
            search_from = match.end()
            continue

        if cursor >= len(user_input):
            values.append(None)
            spans.append((start, cursor))
            break

        delimiter = user_input[cursor]
        if delimiter in _QUERY_DELIMITERS:
            closing = user_input.find(delimiter, cursor + 1)
            if closing < 0:
                values.append(None)
                spans.append((start, len(user_input)))
                break
            if closing + 1 < len(user_input) and (
                user_input[closing + 1].isalnum() or user_input[closing + 1] == "_"
            ):
                values.append(None)
                spans.append((start, len(user_input)))
                break
            values.append(user_input[cursor + 1 : closing])
            end = closing + 1
            spans.append((start, end))
            search_from = end
            continue

        # The unquoted form exists only for assignments. ``query value`` is
        # ordinary prose and intentionally remains model-interpreted.
        if not assignment:
            search_from = match.end()
            continue
        if whitespace_after_assignment and _OTHER_ARGUMENT_PREFIX.match(
            user_input,
            cursor,
        ):
            # ``query= path=docs`` is an empty query followed by another
            # argument, not a request to search for the literal ``path=docs``.
            values.append(None)
            spans.append((start, cursor))
            search_from = cursor
            continue

        end = cursor
        while end < len(user_input):
            character = user_input[end]
            if character.isspace() or character in _UNQUOTED_TERMINATORS:
                break
            end += 1
        if end == cursor:
            values.append(None)
            spans.append((start, cursor))
            search_from = max(cursor, match.end())
            continue

        values.append(user_input[cursor:end])
        spans.append((start, end))
        search_from = end

    return tuple(values), tuple(spans)


def parse_search_request(user_input: str) -> SearchRequestBinding:
    """Parse only explicit query syntax, then derive scope from query-masked text."""

    query_values, spans = _scan_explicit_queries(user_input)
    masked_input = _mask_spans(user_input, spans)

    if any(value is None or not _valid_query(value) for value in query_values):
        query_status = ExplicitQueryStatus.INVALID
        query = None
    else:
        distinct_values = tuple(dict.fromkeys(value for value in query_values if value is not None))
        if len(distinct_values) > 1:
            query_status = ExplicitQueryStatus.AMBIGUOUS
            query = None
        elif distinct_values:
            query_status = ExplicitQueryStatus.VALID
            query = distinct_values[0]
        else:
            query_status = ExplicitQueryStatus.ABSENT
            query = None

    return SearchRequestBinding(
        query_status=query_status,
        query=query,
        path=extract_explicit_relative_path(masked_input),
        has_explicit_path=has_explicit_relative_path_reference(masked_input),
        root_indexes=requested_root_indexes(masked_input),
    )
