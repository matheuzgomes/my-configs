import ast

import pytest

from quality_gates.integrity import CONSTANT, CONSTANT_RULE, Finding, _constant_asserts, _is_constant


def _expression(source: str) -> ast.expr:
    return ast.parse(source, mode="eval").body


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("1", True),
        ("x", False),
        ("[1]", True),
        ("[x]", True),
        ("[*x]", False),
        ("{}", True),
        ("{x: 1}", True),
        ("{**x}", False),
        ("(y := 1)", True),
        ("(y := x)", False),
        ("not 1", True),
        ("not x", False),
        ("1 if True else x", True),
        ("x if True else 1", False),
        ("1 if 0 else x", False),
        ("x if 0 else 1", True),
        ("1 if x else 2", False),
        ("1 == 1", True),
        ("x == x", True),
        ("x == 1", False),
        ("1 < 2", True),
        ("x < 2", False),
        ("len(x) >= 0", True),
        ("(1 and 2) == 3", True),
        ("(1 and x) == 3", False),
        ("1 or 2", True),
        ("1 or x", True),
        ("x or 1", True),
        ("x or y", False),
        ("0 and x", True),
        ("x and y", False),
        ("1 and 2", True),
        ("lambda: 1", True),
        ("__debug__", True),
        ("isinstance(x, object)", True),
        ("isinstance(x, int)", False),
        ("x.attr", False),
    ],
)
def test_an_assert_expression_is_constant_only_when_it_checks_nothing(source: str, *, expected: bool) -> None:
    assert _is_constant(_expression(source)) == expected


def test_a_constant_assert_is_reported_with_the_rule_and_message() -> None:
    assert list(_constant_asserts(ast.parse("assert 1\n"))) == [Finding(1, CONSTANT_RULE, CONSTANT)]
