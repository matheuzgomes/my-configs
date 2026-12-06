import ast

import pytest

from quality_gates.integrity import _is_isinstance_of_object, _is_len, _is_nonnegative_len


def _expr(source: str) -> ast.expr:
    return ast.parse(source, mode="eval").body


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("len(x)", True),
        ("len(x.items)", True),
        ("len(x, y)", False),
        ("len()", False),
        ("len", False),
        ("x", False),
        ("size(x)", False),
        ("obj.len(x)", False),
    ],
)
def test_a_one_argument_call_to_len_is_a_len_call(source: str, *, expected: bool) -> None:
    assert _is_len(_expr(source)) is expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("len(x) >= 0", True),
        ("0 <= len(x)", True),
        ("len(x) >= 1", False),
        ("len(x) > 0", False),
        ("0 < len(x)", False),
        ("1 <= len(x)", False),
        ("len(x) <= 0", False),
        ("0 >= len(x)", False),
        ("len(x) == 0", False),
        ("0 <= len(x) <= 5", False),
        ("x >= 0", False),
        ("x <= 0", False),
        ("0 <= x", False),
    ],
)
def test_a_comparison_of_len_with_zero_is_nonnegative(source: str, *, expected: bool) -> None:
    node = _expr(source)
    assert isinstance(node, ast.Compare)
    assert _is_nonnegative_len(node) is expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("isinstance(x, object)", True),
        ("isinstance(x, int)", False),
        ("isinstance(x)", False),
        ("isinstance(x, object, y)", False),
        ("len(x, object)", False),
        ("foo(x, object)", False),
        ("isinstance", False),
        ("x", False),
    ],
)
def test_an_isinstance_check_against_object_is_a_tautology(source: str, *, expected: bool) -> None:
    assert _is_isinstance_of_object(_expr(source)) is expected
