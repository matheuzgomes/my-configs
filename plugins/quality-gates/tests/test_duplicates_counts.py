import ast
from pathlib import Path

import pytest

from quality_gates import duplicates as module
from quality_gates import source
from quality_gates.duplicates import Side

ADD = "def __add__(self, other):\n    total = self.value + other.value\n    return total\n"
COMBINE = "def combine(self, other):\n    total = self.value + other.value\n    return total\n"
SIDES = ADD + "\n" + COMBINE
BOILERPLATE = [
    ("def __len__(self):\n    return 1\n", "__len__", True),
    ("def helper__(x):\n    total = x + 1\n    return total * 2\n", "helper__", False),
    ("def one(x):\n    return x\n", "one", True),
    ("def two(x):\n    y = x\n    return y\n", "two", False),
    ("def stubs(x):\n    pass\n    raise NotImplementedError\n", "stubs", True),
]
STATEMENTS = [
    ("pass", True),
    ("raise ValueError", True),
    ('"""doc"""', True),
    ("x = 1", False),
    ("foo()", False),
]


def _function(text: str, name: str) -> source.Function:
    return next(function for function in source.functions(source.parse(text)) if function.node.name == name)


def _side(relative: str, name: str) -> Side:
    return Side(relative, _function(SIDES, name))


@pytest.mark.parametrize(
    ("first_name", "second_name"),
    [("__add__", "combine"), ("combine", "__add__")],
    ids=["first-dunder", "second-dunder"],
)
def test_a_dunder_on_either_side_is_not_counted(first_name: str, second_name: str) -> None:
    first = _side("app/a.py", first_name)
    second = _side("app/b.py", second_name)
    assert module._counts(0.95, first, second) is False


def test_a_pair_at_the_source_threshold_is_counted() -> None:
    first = _side("app/a.py", "combine")
    second = _side("app/b.py", "combine")
    assert module._counts(0.8, first, second) is True


def test_a_pair_at_the_threshold_with_a_test_side_is_not_counted() -> None:
    first = _side("tests/test_a.py", "combine")
    second = _side("app/b.py", "combine")
    assert module._counts(0.85, first, second) is False


@pytest.mark.parametrize(("text", "name", "expected"), BOILERPLATE)
def test_a_function_is_boilerplate_by_dunder_name_or_stub_body(text: str, name: str, *, expected: bool) -> None:
    assert module._is_boilerplate(_function(text, name).node) is expected


@pytest.mark.parametrize(("text", "expected"), STATEMENTS)
def test_a_statement_is_a_stub_when_it_is_pass_raise_or_a_bare_constant(text: str, *, expected: bool) -> None:
    statement = ast.parse(text).body[0]
    assert module._is_stub(statement) is expected


def test_a_function_with_three_copies_names_them_all_without_a_more_clause() -> None:
    copies = [
        (0.9, _side("app/a.py", "combine")),
        (0.85, _side("app/b.py", "combine")),
        (0.8, _side("app/c.py", "combine")),
    ]
    violation = module._violation(Path("/repo"), _side("app/main.py", "combine"), copies)
    assert violation.message == (
        "near-copies 3 functions; closest: app/a.py:5 combine (0.90), app/b.py:5 combine (0.85), "
        "app/c.py:5 combine (0.80): extract what they share, or make them differ in purpose"
    )
