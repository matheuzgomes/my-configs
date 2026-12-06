import ast

import pytest

from quality_gates.integrity import (
    _alias_bindings,
    _callee,
    _is_builtin,
    _value_nodes,
    aliases_of,
    dotted,
)


def _expr(text: str) -> ast.expr:
    return ast.parse(text, mode="eval").body


def _bindings(text: str) -> list[tuple[str, str]]:
    tree: ast.Module = ast.parse(text)
    return [(name, ast.unparse(value)) for node in ast.walk(tree) for name, value in _alias_bindings(node)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("import pytest as pt\n", {"pt": "pytest"}),
        ("from pytest import skip as s\n", {"s": "pytest.skip"}),
        ("import pytest as pt\nq = pt.mark\n", {"pt": "pytest", "q": "pytest.mark"}),
        ("import pytest as pt\nq: object = pt.mark\n", {"pt": "pytest", "q": "pytest.mark"}),
        ("import pytest as pt\nif (r := pt.mark):\n    pass\n", {"pt": "pytest", "r": "pytest.mark"}),
        ("import pytest as pt\nq = r = pt.mark\n", {"pt": "pytest", "q": "pytest.mark", "r": "pytest.mark"}),
        ("import pytest as pt\na, b = pt.raises, pt.skip\n", {"pt": "pytest", "a": "pytest.raises", "b": "pytest.skip"}),
        ("import pytest as pt\na, b = pt.raises, pt.skip, pt.fail\n", {"pt": "pytest"}),
        ("import pytest as pt\na, b = f()\n", {"pt": "pytest"}),
        ("import pytest as pt\nb = a\na = pt\n", {"pt": "pytest", "a": "pytest", "b": "pytest"}),
        ("x = 1\n", {}),
    ],
)
def test_aliases_of_maps_each_local_name_to_the_dotted_name_it_stands_for(text: str, expected: dict[str, str]) -> None:
    assert aliases_of(ast.parse(text)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("q = pt.mark", [("q", "pt.mark")]),
        ("q: object = pt.mark", [("q", "pt.mark")]),
        ("q: object", []),
        ("(r := pt.mark)", [("r", "pt.mark")]),
        ("a, b = pt.raises, pt.skip", [("a", "pt.raises"), ("b", "pt.skip")]),
        ("a, b = f()", []),
    ],
)
def test_alias_bindings_pairs_each_bound_name_with_its_value(text: str, expected: list[tuple[str, str]]) -> None:
    assert _bindings(text) == expected


@pytest.mark.parametrize(
    ("text", "aliases", "expected"),
    [
        ("pt", {"pt": "pytest"}, "pytest"),
        ("x", {}, "x"),
        ("pt.mark", {"pt": "pytest"}, "pytest.mark"),
        ("f().attr", {}, None),
        ("d[0]", {}, None),
    ],
)
def test_dotted_resolves_names_and_attributes_or_gives_none(text: str, aliases: dict[str, str], expected: str | None) -> None:
    assert dotted(_expr(text), aliases) == expected


def test_value_nodes_skip_the_annotation_of_an_annotated_assignment() -> None:
    statement: ast.stmt = ast.parse("x: int = 1").body[0]
    assert [type(node).__name__ for node in _value_nodes(statement)] == ["AnnAssign", "Name", "Constant", "Store"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("f", "f"), ("obj.run", "run"), ("d[0]", ""), ("g()", "")],
)
def test_callee_is_the_called_name_or_empty(text: str, expected: str) -> None:
    assert _callee(_expr(text)) == expected


@pytest.mark.parametrize(
    ("text", "name", "expected"),
    [("skip", "skip", True), ("other", "skip", False), ("pytest.skip", "skip", False)],
)
def test_is_builtin_matches_only_the_bare_name(text: str, name: str, *, expected: bool) -> None:
    assert _is_builtin(_expr(text), name) is expected
