from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.cognitive import LIMIT, RULE, _by_qualname, _configured_limit, _worse, cognitive, limit_for
from quality_gates.violation import Violation
from tests.test_analyzers import NESTED

WORSE = NESTED.replace("                        a -= 1\n", "                        a -= 1\n                        if b:\n                            b -= 1\n")
HELP = "split the function or flatten its branches"


def judge(path: Path, before: str, after: str) -> list[Violation]:
    return cognitive(path, before, after, source.changed_lines(before, after))


def test_the_gate_limit_applies_without_repository_config(repository: Path) -> None:
    assert limit_for(repository / "src" / "m.py") == LIMIT


def test_the_nearest_repository_limit_is_the_one_that_counts(repository: Path) -> None:
    (repository / "pyproject.toml").write_text("[tool.complexipy]\nmax-complexity-allowed = 3\n", encoding="utf-8")
    (repository / "src" / "pyproject.toml").write_text("[tool.complexipy]\nmax-complexity-allowed = 5\n", encoding="utf-8")
    assert limit_for(repository / "src" / "m.py") == 5


def test_a_new_function_over_the_limit_is_reported_with_its_exact_violation(repository: Path) -> None:
    path = repository / "src" / "m.py"
    assert judge(path, "", NESTED) == [
        Violation(str(path), 1, RULE, f"cognitive complexity 15 exceeds {LIMIT} (new function): {HELP}", "tangled"),
    ]


def test_a_worsened_legacy_function_reports_the_score_it_had(repository: Path) -> None:
    path = repository / "src" / "m.py"
    assert judge(path, NESTED, WORSE) == [
        Violation(str(path), 1, RULE, f"cognitive complexity 21 exceeds {LIMIT} (was 15): {HELP}", "tangled"),
    ]


@pytest.mark.parametrize(
    ("now", "was", "expected"),
    [
        pytest.param(None, None, False, id="a function not measured is not worse"),
        pytest.param(LIMIT, None, False, id="a new function at the limit is within it"),
        pytest.param(LIMIT + 1, None, True, id="a new function over the limit is worse"),
        pytest.param(LIMIT + 1, LIMIT + 1, False, id="an unchanged score is not worse"),
        pytest.param(LIMIT + 2, LIMIT + 1, True, id="a higher score is worse"),
        pytest.param(LIMIT + 1, LIMIT + 2, False, id="a lower score is not worse"),
    ],
)
def test_worse_flags_only_a_function_above_the_limit_that_grew(now: int | None, was: int | None, *, expected: bool) -> None:
    assert _worse(now, was, LIMIT) is expected


def test_a_redefined_name_keeps_its_highest_score() -> None:
    tree = source.functions(source.parse("def dup(a):\n    return a\n\n\ndef dup(a):\n    return a\n"))
    assert _by_qualname(tree, {1: 9, 5: 2}) == {"dup": 9}


def test_a_function_scored_zero_is_reported_as_zero() -> None:
    tree = source.functions(source.parse("def one():\n    return 1\n"))
    assert _by_qualname(tree, {1: 0}) == {"one": 0}


@pytest.mark.parametrize("content", ["tool = 1\n", "[tool]\nruff = 1\n", "[tool]\ncomplexipy = 1\n"], ids=["tool-not-a-table", "ruff-value", "complexipy-value"])
def test_a_pyproject_with_a_non_table_tool_value_reads_as_no_limit(tmp_path: Path, content: str) -> None:
    (tmp_path / "pyproject.toml").write_text(content, encoding="utf-8")
    assert _configured_limit(tmp_path) is None
