import ast
from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.passthrough import _called_name, _callee, _owners, passthrough
from quality_gates.violation import Violation

FORWARD_MESSAGE = "pass-through function is not allowed: call {callee} directly, or give this function work of its own"


def _first(text: str) -> source.FunctionNode:
    node = ast.parse(text).body[0]
    assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    return node


def _call(text: str) -> ast.Call:
    node = ast.parse(text, mode="eval").body
    assert isinstance(node, ast.Call)
    return node


def test_forwarding_function_is_reported_with_its_location():
    after = "def run(a):\n    return mod.run(a)\n"
    found = passthrough(Path("pkg/m.py"), "", after, source.changed_lines("", after))
    assert found == [
        Violation("pkg/m.py", 1, "pass-through", FORWARD_MESSAGE.format(callee="mod.run"), "run"),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "@cache\ndef run(a):\n    return mod.run(a)\n", None, id="test_decorated_forward_is_not_reported"
        ),
        pytest.param("def __run(a):\n    return mod.run(a)\n", None, id="test_dunder_named_forward_is_not_reported"),
        pytest.param(
            "def run(a):\n    mod.run(a)\n    return mod.run(a)\n",
            None,
            id="test_forward_after_another_statement_is_not_reported",
        ),
        pytest.param(
            "async def run(a):\n    return await mod.run(a)\n", "mod.run", id="test_awaited_forward_is_reported"
        ),
        pytest.param(
            "def run(*args):\n    return mod.run(*args)\n", "mod.run", id="test_star_parameter_forward_is_reported"
        ),
        pytest.param("def run(self):\n    return mod.run()\n", None, id="test_forward_without_parameters_is_not_reported"),
        pytest.param("def run(a):\n    return mod.run(1)\n", None, id="test_forward_of_a_constant_is_not_reported"),
    ],
)
def test_the_callee_of_a_function_body_is_reported_only_for_a_plain_forward(text: str, expected: str | None):
    assert _callee(_first(text)) == expected


@pytest.mark.parametrize(
    ("function", "callee", "expected"),
    [
        ("run", "run", "mod.run"),
        ("run", "other", None),
        ("_run", "run", "mod.run"),
        ("run", "_run", "mod._run"),
        ("_run_", "_run_", "mod._run_"),
        ("Xrun", "_Xrun", "mod._Xrun"),
        ("Xrun", "run", None),
        ("Abc", "Abc", None),
    ],
)
def test_forward_is_reported_only_to_a_callee_of_the_same_name(function: str, callee: str, expected: str | None):
    assert _callee(_first(f"def {function}(a):\n    return mod.{callee}(a)\n")) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("run(a)", "run"),
        ("mod.run(a)", "run"),
        ("things[0](a)", ""),
    ],
)
def test_called_name_is_the_callee_identifier(text: str, expected: str):
    assert _called_name(_call(text)) == expected


def test_owners_of_a_missing_tree_are_empty():
    assert _owners(None) == {}
