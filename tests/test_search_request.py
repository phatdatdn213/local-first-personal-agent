"""Contracts for narrow, explicit local-search request parsing."""

from __future__ import annotations

import pytest

from src.core.search_request import (
    MAX_QUERY_CHARS,
    ExplicitQueryStatus,
    parse_search_request,
)


@pytest.mark.parametrize(
    ("user_input", "expected_query"),
    (
        ("Tìm query=Needle trên mọi root", "Needle"),
        ('Tìm QUERY = "Khách Hàng ĐẶC BIỆT"', "Khách Hàng ĐẶC BIỆT"),
        ("Tìm query='cụm từ Unicode'", "cụm từ Unicode"),
        ("Tìm query=`MiXeD Case`", "MiXeD Case"),
        ('Tìm query "quoted value"', "quoted value"),
        ("Tìm query `backtick value`", "backtick value"),
    ),
)
def test_explicit_query_forms_preserve_exact_value(
    user_input: str,
    expected_query: str,
) -> None:
    binding = parse_search_request(user_input)

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.query == expected_query


@pytest.mark.parametrize(
    "user_input",
    (
        "Tìm literal `needle`",
        'Tìm chuỗi "needle"',
        "Tìm query needle",
        'Tìm query"needle"',
        "Tìm myquery=needle",
        "Tìm search_query=needle",
        "Giải thích query là gì",
    ),
)
def test_non_contract_phrases_remain_model_interpreted(user_input: str) -> None:
    binding = parse_search_request(user_input)

    assert binding.query_status is ExplicitQueryStatus.ABSENT
    assert binding.query is None


@pytest.mark.parametrize(
    "user_input",
    (
        "Tìm query=",
        "Tìm query=, path=docs",
        "Tìm query=; path=docs",
        'Tìm query=""',
        "Tìm query='   '",
        'Tìm query="unclosed',
        "Tìm query `unclosed",
        'Tìm query="line\nbreak"',
        'Tìm query="line\rbreak"',
        'Tìm query="nul\x00byte"',
        'Tìm query="broken"suffix',
        "Tìm query= path=docs",
        "Tìm query= root_index=1",
        "Tìm query= root 1",
    ),
)
def test_malformed_or_empty_explicit_query_is_invalid(user_input: str) -> None:
    binding = parse_search_request(user_input)

    assert binding.query_status is ExplicitQueryStatus.INVALID
    assert binding.query is None


def test_query_over_character_limit_is_invalid() -> None:
    binding = parse_search_request(f'query="{"x" * (MAX_QUERY_CHARS + 1)}"')

    assert binding.query_status is ExplicitQueryStatus.INVALID
    assert binding.query is None


def test_duplicate_exact_query_values_are_allowed() -> None:
    binding = parse_search_request(
        'query="Same Value" rồi query=`Same Value`',
    )

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.query == "Same Value"


def test_unquoted_query_may_itself_contain_an_argument_like_literal() -> None:
    binding = parse_search_request("query=path=docs")

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.query == "path=docs"
    assert binding.path is None
    assert binding.has_explicit_path is False


def test_query_syntax_inside_a_quoted_value_is_not_counted_twice() -> None:
    binding = parse_search_request(
        'query="literal query=inside and query `also inside`"',
    )

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.query == "literal query=inside and query `also inside`"


@pytest.mark.parametrize(
    "user_input",
    (
        "query=one query=two",
        'query="Needle" query="needle"',
        'query `one` rồi query="two"',
    ),
)
def test_multiple_distinct_query_values_are_ambiguous(user_input: str) -> None:
    binding = parse_search_request(user_input)

    assert binding.query_status is ExplicitQueryStatus.AMBIGUOUS
    assert binding.query is None


def test_one_invalid_query_makes_the_whole_binding_invalid() -> None:
    binding = parse_search_request('query="valid" rồi query=""')

    assert binding.query_status is ExplicitQueryStatus.INVALID
    assert binding.query is None


@pytest.mark.parametrize(
    "query_expression",
    (
        "query=src/core",
        'query="src/core"',
        'query="../outside"',
        'query="root 2"',
        'query="path=private root_index=2"',
    ),
)
def test_query_text_never_contaminates_search_scope(query_expression: str) -> None:
    binding = parse_search_request(query_expression)

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.path is None
    assert binding.has_explicit_path is False
    assert binding.root_indexes == ()


def test_scope_is_parsed_only_from_text_outside_query_spans() -> None:
    binding = parse_search_request(
        'query="src/private root 9 ../outside" path=reports root_index=2',
    )

    assert binding.query_status is ExplicitQueryStatus.VALID
    assert binding.query == "src/private root 9 ../outside"
    assert binding.path == "reports"
    assert binding.has_explicit_path is True
    assert binding.root_indexes == (2,)


def test_ambiguous_query_spans_are_still_masked_before_scope_parsing() -> None:
    binding = parse_search_request(
        'query="src/one root 8" query="src/two root 9" path=docs root 1',
    )

    assert binding.query_status is ExplicitQueryStatus.AMBIGUOUS
    assert binding.path == "docs"
    assert binding.has_explicit_path is True
    assert binding.root_indexes == (1,)


def test_binding_repr_does_not_disclose_query_or_path() -> None:
    query_marker = "PRIVATE_QUERY_MARKER"
    path_marker = "private/path"
    binding = parse_search_request(
        f'query="{query_marker}" path={path_marker} root_index=1',
    )

    rendered = repr(binding)
    assert query_marker not in rendered
    assert path_marker not in rendered
    assert ExplicitQueryStatus.VALID.value in rendered
