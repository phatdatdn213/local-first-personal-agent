"""Tests for cosine similarity."""

from src.memory.long_term import _cosine_similarity


def test_cosine_identical():
    vec = [1.0, 0.0, 0.0]
    assert _cosine_similarity(vec, vec) == 1.0


def test_cosine_orthogonal():
    a = [1.0, 0.0]
    b = [0.0, 1.0]
    assert _cosine_similarity(a, b) == 0.0
