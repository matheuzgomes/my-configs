import ast

import pytest

from quality_gates import source as module

DECORATED = "@decorate\ndef f():\n    x = 1\n    return x\n"


@pytest.mark.parametrize(
    ("line", "expected"),
    [(0, False), (1, True), (4, True), (5, False)],
)
def test_an_edit_touches_a_function_on_its_first_and_last_line_only(*, line: int, expected: bool) -> None:
    (function,) = module.functions(ast.parse(DECORATED))
    assert function.touches(frozenset({line})) is expected


def test_a_null_byte_is_reported_as_a_syntax_error() -> None:
    error = module.syntax_error("x = 1\x00")
    assert isinstance(error, SyntaxError)


def test_functions_under_a_plain_block_keep_their_scope_names() -> None:
    tree = ast.parse("if True:\n    class A:\n        def m(self):\n            def inner():\n                pass\n")
    assert [function.qualname for function in module.functions(tree)] == ["A.m", "A.m.<locals>.inner"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('def f():\n    "doc"\n    a = 1\n    b = 2\n', ["a = 1", "b = 2"]),
        ("def f():\n    a = 1\n    b = 2\n", ["a = 1", "b = 2"]),
    ],
)
def test_the_statements_after_a_docstring_are_returned(source: str, expected: list[str]) -> None:
    (node,) = ast.parse(source).body
    assert [ast.unparse(statement) for statement in module.body_without_docstring(node)] == expected


def test_a_single_inserted_line_is_the_only_change_in_a_long_repeated_file() -> None:
    before = "\n".join(["x = 1"] * 5 + ["def f():"] + ["    return 1"] * 200) + "\n"
    after = before.replace("def f():", "def f():\n    y = 2", 1)
    assert module.changed_lines(before, after) == frozenset({7})
