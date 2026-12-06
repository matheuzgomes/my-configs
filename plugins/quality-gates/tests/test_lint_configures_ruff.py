from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.lint import Finding, _changed_function, _configures_ruff, _function_findings, _names_a_code, _violation, lint
from tests.test_analyzers import LONG, run


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        pytest.param("pyproject.toml", "[tool.ruff]\nline-length = 100\n", True, id="a pyproject with a ruff table configures ruff"),
        pytest.param("pyproject.toml", "[tool.black]\nline-length = 100\n", False, id="a pyproject with other tools does not"),
        pytest.param("pyproject.toml", "[project]\nname = 'x'\n", False, id="a pyproject without a tool table does not"),
        pytest.param("ruff.toml", "line-length = 100\n", True, id="a ruff.toml always configures ruff"),
        pytest.param(".ruff.toml", "line-length = 100\n", True, id="a .ruff.toml always configures ruff"),
        pytest.param("pyproject.toml", "tool = 1\n", False, id="a tool value that is not a table does not configure ruff"),
        pytest.param("pyproject.toml", "[tool]\nruff = 1\n", False, id="a ruff value that is an int does not configure ruff"),
        pytest.param("pyproject.toml", '[tool]\nruff = "x"\n', False, id="a ruff value that is a string does not configure ruff"),
        pytest.param("pyproject.toml", "[tool]\nruff = []\n", False, id="a ruff value that is a list does not configure ruff"),
    ],
)
def test_only_a_pyproject_with_a_ruff_table_configures_ruff(tmp_path: Path, name: str, content: str, *, expected: bool) -> None:
    candidate = tmp_path / name
    candidate.write_text(content, encoding="utf-8")
    assert _configures_ruff(candidate) == expected


@pytest.mark.parametrize(
    ("lines", "code", "row", "expected"),
    [
        pytest.param(["TOKEN = 'ABC_DEF'"], "S105", 1, True, id="a secret-named code on the flagged line is not a password"),
        pytest.param(["PASSWORD = 'hunter2'"], "S105", 1, False, id="a literal password is reported"),
        pytest.param(["X = 1", "TOKEN = 'ABC_DEF'"], "S105", 2, True, id="the flagged line is found by its own row"),
        pytest.param(["X = 1", "TOKEN = 'ABC_DEF'"], "S105", 1, False, id="the line above the flagged one is not checked"),
        pytest.param(["TOKEN = 'ABC_DEF'"], "S105", 0, False, id="a row before the first line is not a code"),
        pytest.param(["TOKEN = 'ABC_DEF'"], "S105", 2, False, id="a row past the last line is not a code"),
        pytest.param(["TOKEN = 'ABC_DEF'"], "E501", 1, False, id="another rule is never a code"),
    ],
)
def test_a_secret_finding_names_a_code_only_on_its_own_line(lines: list[str], code: str, row: int, *, expected: bool):
    assert _names_a_code(Finding(code, row, "message"), lines) == expected


@pytest.mark.parametrize(
    ("text", "changed", "expected"),
    [
        pytest.param("def f():\n    return 1\n", frozenset({2}), True, id="a changed line inside the function"),
        pytest.param("def f():\n    return 1\n", frozenset({5}), False, id="a changed line outside the function"),
    ],
)
def test_a_function_counts_as_changed_only_when_a_changed_line_is_inside_it(text: str, changed: frozenset[int], *, expected: bool):
    function = source.functions(source.parse(text))[0]
    assert _changed_function(function, changed) == expected


def test_a_missing_function_is_not_changed():
    assert _changed_function(None, frozenset({1})) is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("def f(a):\n    return 1\n", set(), id="a rule outside the function rules is not a function finding"),
        pytest.param(LONG, {("PLR0915", "long")}, id="a function rule is keyed by the function's name"),
    ],
)
def test_function_findings_key_only_function_rules_by_function(repository: Path, text: str, expected: set[tuple[str, str]]):
    assert _function_findings(repository / "src" / "m.py", text) == expected


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        pytest.param(1, "x = 1", id="a row inside the file is its stripped line"),
        pytest.param(2, "y = 2", id="the last row is its stripped line"),
        pytest.param(0, "0", id="a row before the first line is its number"),
        pytest.param(3, "3", id="a row past the last line is its number"),
    ],
)
def test_a_violation_anchors_on_its_line_or_its_row_number(row: int, expected: str):
    violation = _violation(Path("src/m.py"), Finding("E501", row, "too long"), ["x = 1", "  y = 2  "], {})
    assert violation.anchor == expected


def test_lint_keeps_line_findings_and_function_findings_together(repository: Path):
    after = "import os\n" + LONG
    assert run(lint, repository / "src" / "m.py", "", after) == [("F401", "import os"), ("PLR0915", "long")]


