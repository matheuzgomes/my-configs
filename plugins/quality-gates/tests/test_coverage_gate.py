import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import coverage_gate, hooks, state, tools, working_run
from quality_gates.violation import Violation

CALC = "def add(a, b):\n    return a + b\n"
TEST_CALC = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
WITH_SUB = CALC + "\n\ndef sub(a, b):\n    result = a - b\n    return result\n"
TESTED_SUB = "from calc import add, sub\n\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\ndef test_sub():\n    assert sub(3, 1) == 2\n"
TOTAL = "def add(a, b):\n    total = a + b\n    return total\n"
NEW_MODULE = "def double(x):\n    return 2 * x\n"
TESTS = ["tests/test_calc.py"]


@pytest.fixture(autouse=True)
def _clear_skips():
    tools.clear_skipped()


def _git(repo: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _commit(repo: Path, files: dict[str, str]) -> None:
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")


def _venv(repo: Path) -> None:
    python = repo / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    (repo / ".venv" / "lib" / "python3" / "site-packages" / "pytest_cov").mkdir(parents=True)


def _status(repo: Path) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.fixture
def project(repository: Path) -> Path:
    (repository / ".gitignore").write_text(".venv/\n__pycache__/\n", encoding="utf-8")
    _commit(repository, {"calc.py": CALC, "tests/test_calc.py": TEST_CALC, "conftest.py": ""})
    _venv(repository)
    return repository


def test_a_changed_line_no_test_ran_is_owed_a_test_with_the_first_missed_line(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    [found] = coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], TESTS)
    assert found.rule == coverage_gate.RULE
    assert found.message == coverage_gate.MESSAGE.format(lines="6-7")
    assert found.line == 6


def test_a_function_a_test_calls_owes_nothing(project: Path):
    _write(project, {"calc.py": WITH_SUB, "tests/test_calc.py": TESTED_SUB})
    changes = [(project / "calc.py", CALC, WITH_SUB), (project / "tests/test_calc.py", TEST_CALC, TESTED_SUB)]
    assert coverage_gate.owed(project, changes, TESTS) == []
    assert not tools.skipped()


def test_a_changed_line_that_a_test_already_ran_owes_nothing(project: Path):
    _write(project, {"calc.py": TOTAL})
    assert coverage_gate.owed(project, [(project / "calc.py", CALC, TOTAL)], TESTS) == []
    assert not tools.skipped()


def test_a_new_module_no_test_imports_is_owed_a_test_of_its_behaviour(project: Path):
    _write(project, {"extra.py": NEW_MODULE})
    [found] = coverage_gate.owed(project, [(project / "extra.py", "", NEW_MODULE)], TESTS)
    assert found.rule == coverage_gate.RULE
    assert found.message == coverage_gate.UNIMPORTED
    assert found.line == 1


@pytest.mark.parametrize(
    ("name", "before", "after", "gone"),
    [
        pytest.param("tests/test_calc.py", TEST_CALC, TESTED_SUB, ".venv", id="test_a_changed_test_file_alone_runs_nothing"),
        pytest.param("calc.py", CALC, WITH_SUB, ".venv", id="test_without_a_virtualenv_the_check_does_not_apply_and_is_silent"),
        pytest.param(
            "calc.py",
            CALC,
            WITH_SUB,
            ".venv/lib/python3/site-packages/pytest_cov",
            id="test_without_pytest_cov_in_the_virtualenv_the_check_does_not_apply_and_is_silent",
        ),
    ],
)
def test_without_the_check_its_files_owe_nothing(project: Path, name: str, before: str, after: str, gone: str) -> None:
    _write(project, {name: after})
    shutil.rmtree(project / gone)
    assert coverage_gate.owed(project, [(project / name, before, after)], TESTS) == []
    assert not tools.skipped()


def test_no_test_file_to_run_owes_nothing(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    assert coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], []) == []


def test_the_run_leaves_the_repository_as_it_was(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    before = _status(project)
    found = coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], TESTS)
    assert len(found) == 1
    assert _status(project) == before
    assert not (project / ".coverage").exists()


def test_a_measured_missing_line_of_a_changed_file_is_judged_without_a_run(project: Path, runs: list[Path]):
    _write(project, {"calc.py": WITH_SUB})
    working_run.forget()
    [found] = coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], TESTS, {"calc.py": {6, 7}})
    assert found.rule == coverage_gate.RULE
    assert found.message == coverage_gate.MESSAGE.format(lines="6-7")
    assert runs == []


def test_a_measured_file_that_names_no_repository_file_falls_back_to_the_gate_run(project: Path, runs: list[Path]):
    _write(project, {"calc.py": WITH_SUB})
    [found] = coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], TESTS, {"elsewhere.py": {1}})
    assert found.message == coverage_gate.MESSAGE.format(lines="6-7")
    assert len(runs) == 1


def test_uncovered_lines_are_written_as_compact_ranges():
    assert coverage_gate._ranges([12, 13, 14, 30]) == "12-14, 30"


def _gap(anchor: str, rule: str = coverage_gate.RULE) -> Violation:
    return Violation("calc.py", 1, rule, coverage_gate.MESSAGE, anchor)


@pytest.mark.parametrize(
    ("anchor", "rule", "minor"),
    [
        pytest.param("1 lines", coverage_gate.RULE, True, id="test_a_gap_of_one_line_in_an_imported_file_is_minor"),
        pytest.param("2 lines", coverage_gate.RULE, True, id="test_a_gap_of_two_lines_in_an_imported_file_is_minor"),
        pytest.param("3 lines", coverage_gate.RULE, False, id="test_a_gap_of_a_range_of_three_lines_is_not_minor"),
        pytest.param("3 lines", coverage_gate.RULE, False, id="test_a_gap_of_two_ranges_totalling_three_lines_is_not_minor"),
        pytest.param("1 lines", "tests-green", False, id="test_a_violation_of_another_rule_is_never_minor"),
    ],
)
def test_only_a_coverage_gap_of_at_most_two_lines_is_minor(anchor: str, rule: str, *, minor: bool) -> None:
    assert coverage_gate.is_minor(_gap(anchor, rule)) == minor


def test_a_violation_of_an_unimported_file_is_never_minor():
    assert not coverage_gate.is_minor(_gap(coverage_gate.UNIMPORTED_ANCHOR))


def test_a_gap_that_moves_down_keeps_its_key(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    [first] = coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], TESTS, {"calc.py": {6, 7}})
    shifted = "import math\n" + WITH_SUB
    _write(project, {"calc.py": shifted})
    [moved] = coverage_gate.owed(project, [(project / "calc.py", CALC, shifted)], TESTS, {"calc.py": {7, 8}})
    assert moved.key == first.key


def test_a_minor_total_of_at_most_six_lines_is_noted_whole():
    gaps = [_gap("2 lines") for _ in range(3)]
    assert coverage_gate.minor(gaps) == gaps


def test_four_files_with_two_uncovered_lines_each_are_all_owed_a_block():
    gaps = [Violation(f"file{number}.py", 1, coverage_gate.RULE, coverage_gate.MESSAGE, "2 lines") for number in range(4)]
    assert coverage_gate.minor(gaps) == []
    assert hooks._split(gaps, state.MAIN).soft == gaps
