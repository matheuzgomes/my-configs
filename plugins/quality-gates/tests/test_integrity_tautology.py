import ast
from collections.abc import Callable

import pytest

from quality_gates.integrity import (
    _is_falsy_literal,
    _is_tautology,
    _is_truthy_constant,
    _is_truthy_literal,
    _is_zero,
)


def _expr(source: str) -> ast.expr:
    return ast.parse(source, mode="eval").body


@pytest.mark.parametrize(
    ("predicate", "source", "expected"),
    [
        (_is_falsy_literal, "0 and x", True),
        (_is_falsy_literal, "0 and 1", True),
        (_is_falsy_literal, "1 and 2", False),
        (_is_falsy_literal, "1 or 0", False),
        (_is_falsy_literal, "0 or 0", True),
        (_is_falsy_literal, "x or 0", False),
        (_is_falsy_literal, "[]", True),
        (_is_falsy_literal, "[1]", False),
        (_is_falsy_literal, "{}", True),
        (_is_falsy_literal, "{1: 2}", False),
        (_is_falsy_literal, "0", True),
        (_is_falsy_literal, "1", False),
        (_is_falsy_literal, "x", False),
        (_is_truthy_literal, "[]", False),
        (_is_truthy_literal, "[1]", True),
        (_is_truthy_literal, "[*x]", False),
        (_is_truthy_literal, "[*x, 1]", True),
        (_is_truthy_literal, "{}", False),
        (_is_truthy_literal, "{'a': 1}", True),
        (_is_truthy_literal, "{**x}", False),
        (_is_truthy_literal, "{**x, 'a': 1}", True),
        (_is_truthy_literal, "x", False),
        (_is_truthy_constant, "1", True),
        (_is_truthy_constant, "0", False),
        (_is_truthy_constant, "x", False),
        (_is_truthy_constant, "[]", False),
        (_is_truthy_constant, "[1]", True),
        (_is_truthy_constant, "1 == 1", True),
        (_is_tautology, "len(x) >= 0", True),
        (_is_tautology, "0 <= len(x)", True),
        (_is_tautology, "len(x) >= 1", False),
        (_is_tautology, "len(x) < 0", False),
        (_is_tautology, "x == x", True),
        (_is_tautology, "x == y", False),
        (_is_tautology, "x == y == x", False),
        (_is_tautology, "x == y == y", True),
        (_is_tautology, "f() == f()", False),
        (_is_tautology, "1 == 1", True),
        (_is_zero, "0", True),
        (_is_zero, "1", False),
        (_is_zero, "x", False),
    ],
)
def test_each_predicate_decides_the_literal_it_names(
    predicate: Callable[[ast.expr], bool], source: str, *, expected: bool
) -> None:
    assert predicate(_expr(source)) is expected
