"""Narrow, deterministic parsing for user-supplied local file scope."""

from __future__ import annotations

import re
import unicodedata

_NESTED_RELATIVE_PATH = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"
    r"(?![A-Za-z0-9_./-])"
)
_QUOTED_MARKED_PATH = re.compile(
    r"(?:\bpath\s*=\s*|\bfile\s+|\btệp\s+|"
    r"\b(?:read|open)\s+(?:file\s+)?|(?:đọc|mở|xem)\s+(?:(?:file|tệp)\s+)?)"
    r"[`'\"]([^`'\"\r\n]+)[`'\"]",
    flags=re.IGNORECASE,
)
_UNQUOTED_MARKED_PATH = re.compile(
    r"(?:\bpath\s*=\s*|\bfile\s+|\btệp\s+|"
    r"\b(?:read|open)\s+(?:file\s+)?|(?:đọc|mở|xem)\s+(?:(?:file|tệp)\s+)?)"
    r"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)",
    flags=re.IGNORECASE,
)
_QUOTED_PATH_ASSIGNMENT = re.compile(
    r"\bpath\s*=\s*([`'\"])([^`'\"\r\n]+)\1",
    flags=re.IGNORECASE,
)
_UNQUOTED_PATH_ASSIGNMENT = re.compile(
    r"\bpath\s*=\s*(?![`'\"])([^\s,;`'\"\r\n]+)",
    flags=re.IGNORECASE,
)
_NON_WORD = re.compile(r"[^a-z0-9]+")


def _normalize_words(value: str) -> str:
    decomposed = unicodedata.normalize(
        "NFKD",
        value.casefold().replace("đ", "d"),
    )
    without_marks = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(part for part in _NON_WORD.split(without_marks) if part)


def is_safe_relative_path(path: str) -> bool:
    return (
        0 < len(path) <= 1_024
        and "\x00" not in path
        and not path.startswith(("/", "\\"))
        and "\\" not in path
        and all(part not in {"", ".", ".."} for part in path.split("/"))
    )


def requested_root_indexes(user_input: str) -> tuple[int, ...]:
    """Return distinct explicit 1-based/zero root references in input order."""

    normalized = _normalize_words(user_input)
    return tuple(
        dict.fromkeys(
            int(value)
            for value in re.findall(
                r"\broot(?: index)?(?: so)? ([0-9]{1,3})\b",
                normalized,
            )
        )
    )


def _explicit_relative_path_candidates(user_input: str) -> tuple[str, ...]:
    assigned = [
        *(value for _, value in _QUOTED_PATH_ASSIGNMENT.findall(user_input)),
        *_UNQUOTED_PATH_ASSIGNMENT.findall(user_input),
    ]
    if assigned:
        return tuple(dict.fromkeys(path.strip() for path in assigned if path.strip()))
    candidates = [
        *_NESTED_RELATIVE_PATH.findall(user_input),
        *_QUOTED_MARKED_PATH.findall(user_input),
        *(path for path in _UNQUOTED_MARKED_PATH.findall(user_input) if "/" in path or "." in path),
    ]
    return tuple(dict.fromkeys(path.strip() for path in candidates if path.strip()))


def has_explicit_relative_path_reference(user_input: str) -> bool:
    """Whether input contains at least one path-shaped explicit reference."""

    return bool(_explicit_relative_path_candidates(user_input))


def extract_explicit_relative_path(user_input: str) -> str | None:
    """Return one unambiguous, safe relative path or ``None``."""

    paths = tuple(
        path
        for path in _explicit_relative_path_candidates(user_input)
        if is_safe_relative_path(path)
    )
    return paths[0] if len(paths) == 1 else None


def extract_direct_read_arguments(
    user_input: str,
) -> dict[str, object] | None:
    """Extract one explicit relative path and optional 1-based root."""

    path = extract_explicit_relative_path(user_input)
    if path is None:
        return None
    roots = requested_root_indexes(user_input)
    if len(roots) > 1 or (roots and roots[0] < 1):
        return None
    arguments: dict[str, object] = {"path": path}
    if roots:
        arguments["root_index"] = roots[0]
    return arguments


def is_direct_read_request(user_input: str) -> bool:
    """Whether input combines a read verb with one exact relative path."""

    if extract_direct_read_arguments(user_input) is None:
        return False
    normalized = f" {_normalize_words(user_input)} "
    return any(f" {verb} " in normalized for verb in ("doc", "mo", "xem", "read", "open"))


def negates_direct_read_request(user_input: str) -> bool:
    """Whether input explicitly forbids reading/opening a file."""

    for clause in re.split(r"[.!?;,\r\n]+", user_input):
        normalized = _normalize_words(clause)
        if re.search(
            r"\bkhong "
            r"(?:(?:muon|bao gio|duoc(?: phep)?|can(?: phai)?|nen|the|tu dong) ){0,3}"
            r"(?:doc|mo|read|open)\b",
            normalized,
        ):
            return True
        if re.search(
            r"\b(?:do not|don t|must not|never)(?: ever)? "
            r"(?:read|open)\b",
            normalized,
        ):
            return True
        if re.search(
            r"\b(?:đừng|chớ|cấm)\b"
            r"(?:\s+(?:bao\s+giờ|tự\s+động))?"
            r"\s+(?:đọc|mở|read|open)\b",
            clause,
            flags=re.IGNORECASE,
        ):
            return True
    return False
