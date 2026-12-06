import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from quality_gates import baseline, coverage_gate, environment, reports, working_run
from tests.test_state import JSON_DOCUMENTS

CALC ="def add(a, b):\n    return a + b\n"
TEST_CALC = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
WITH_SUB = CALC + "\n\ndef sub(a, b):\n    result = a - b\n    return result\n"
FAILING_CALC = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 4\n"
TESTS = ("tests/test_calc.py",)
CASE = "tests.test_calc::test_add"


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


def test_a_passing_test_file_gives_its_case_as_passed(project: Path):
    found = working_run.run(project, TESTS)
    assert found is not None
    assert CASE in found.report.passed
    assert found.files == TESTS


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(_commit, id="test_a_failing_test_gives_its_case_as_failed"),
        pytest.param(_write, id="test_a_test_file_changed_on_disk_runs_as_it_is_on_disk"),
    ],
)
def test_a_failing_test_file_gives_its_case_as_failed_committed_or_on_disk(project: Path, change: Callable[..., None]):
    change(project, {"tests/test_calc.py": FAILING_CALC})
    found = working_run.run(project, TESTS)
    assert found is not None
    assert CASE in found.report.failed


def test_with_pytest_cov_missing_holds_the_lines_no_test_executed(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    found = working_run.run(project, TESTS)
    assert found is not None
    assert found.missing is not None
    assert found.missing["calc.py"] == {6, 7}


def test_without_pytest_cov_missing_is_none_and_the_report_is_still_there(project: Path):
    shutil.rmtree(project / ".venv" / "lib" / "python3" / "site-packages" / "pytest_cov")
    found = working_run.run(project, TESTS)
    assert found is not None
    assert found.missing is None
    assert CASE in found.report.passed


def test_a_test_name_that_does_not_exist_is_left_out_of_files(project: Path):
    found = working_run.run(project, ("tests/test_calc.py", "tests/test_missing.py"))
    assert found is not None
    assert found.files == TESTS


def test_when_no_test_name_exists_the_run_has_an_empty_report_and_no_files(project: Path):
    found = working_run.run(project, ("tests/test_missing.py",))
    assert found is not None
    assert found.files == ()
    assert found.report.passed == frozenset()
    assert found.report.failed == frozenset()


def test_without_a_virtualenv_run_is_none_and_available_is_false(project: Path):
    shutil.rmtree(project / ".venv")
    assert working_run.run(project, TESTS) is None
    assert working_run.available(project) is False


def test_the_run_leaves_the_repository_as_it_was(project: Path):
    _write(project, {"calc.py": WITH_SUB})
    before = _status(project)
    found = working_run.run(project, TESTS)
    assert found is not None
    assert _status(project) == before
    assert not (project / ".coverage").exists()


def test_the_same_tests_asked_twice_run_pytest_once(project: Path, runs: list[Path]):
    first = working_run.run(project, TESTS)
    second = working_run.run(project, TESTS)
    assert second is first
    assert len(runs) == 1


def test_forget_makes_the_next_run_compute_again(project: Path, runs: list[Path]):
    working_run.run(project, TESTS)
    working_run.forget()
    working_run.run(project, TESTS)
    assert len(runs) == 2


def test_a_run_memoized_in_the_main_thread_is_computed_again_in_another_thread(project: Path, runs: list[Path]):
    working_run.run(project, TESTS)
    worker = threading.Thread(target=working_run.run, args=(project, TESTS))
    worker.start()
    worker.join()
    assert len(runs) == 2


SLOW_INI = '[pytest]\naddopts = -m "not slow"\nmarkers =\n    slow: long running tests\n'
SLOW_ONLY = "import pytest\n\n\n@pytest.mark.slow\ndef test_long():\n    assert True\n"
SLOW_AND_QUICK = "import pytest\n\n\ndef test_quick():\n    assert True\n\n\n@pytest.mark.slow\ndef test_long():\n    assert True\n"
CHECKS = "class Checks:\n    def test_add(self):\n        assert True\n"


def test_a_file_whose_tests_the_configuration_deselects_is_listed_as_deselected(project: Path):
    _commit(project, {"pytest.ini": SLOW_INI, "tests/test_slow.py": SLOW_ONLY})
    found = working_run.run(project, ("tests/test_slow.py",))
    assert found is not None
    assert found.deselected == frozenset({"tests/test_slow.py"})
    assert found.report.passed | found.report.failed | found.report.skipped == frozenset()


def test_a_file_pytest_collects_nothing_from_is_listed_in_files_but_not_as_deselected(project: Path):
    _commit(project, {"tests/test_checks.py": CHECKS})
    found = working_run.run(project, ("tests/test_checks.py",))
    assert found is not None
    assert "tests/test_checks.py" in found.files
    assert "tests/test_checks.py" not in found.deselected


def test_a_file_with_a_reported_case_is_never_listed_as_deselected(project: Path):
    _commit(project, {"pytest.ini": SLOW_INI, "tests/test_mixed.py": SLOW_AND_QUICK})
    found = working_run.run(project, ("tests/test_mixed.py",))
    assert found is not None
    assert found.report.passed == frozenset({"tests.test_mixed::test_quick"})
    assert found.deselected == frozenset()


def test_a_caller_that_truncates_the_names_shares_one_run_with_the_coverage_gate(project: Path, runs: list[Path]):
    names = ["tests/test_calc.py", *(f"tests/test_missing_{index}.py" for index in range(working_run.MAX_TESTS))]
    _write(project, {"calc.py": WITH_SUB})
    working_run.run(project, tuple(names[: working_run.MAX_TESTS]))
    coverage_gate.owed(project, [(project / "calc.py", CALC, WITH_SUB)], names)
    assert len(runs) == 1


def test_a_pytest_run_that_gives_no_report_gives_no_run(project: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(baseline, "run_tests", lambda *_args, **_kwargs: None)
    assert working_run.run(project, TESTS) is None


@pytest.mark.parametrize(("preset", "expected"), [(None, "sysmon"), ("ctrace", "ctrace")])
def test_pytest_sees_coverage_core_as_sysmon_unless_it_was_set_before(project: Path, monkeypatch: pytest.MonkeyPatch, preset: str | None, expected: str):
    monkeypatch.delenv("COVERAGE_CORE", raising=False)
    if preset is not None:
        monkeypatch.setenv("COVERAGE_CORE", preset)

    def pytest_run(*_args: object, **_kwargs: object) -> reports.Report:
        if environment.get("COVERAGE_CORE") == expected:
            return reports.Report(0, frozenset({CASE}), frozenset())
        return reports.Report(0, frozenset(), frozenset({CASE}))

    monkeypatch.setattr(baseline, "run_tests", pytest_run)
    found = working_run.run(project, TESTS)
    assert found is not None
    assert found.report.passed == frozenset({CASE})
    assert os.environ.get("COVERAGE_CORE") == preset


@settings(max_examples=200)
@given(st.one_of(st.binary(), JSON_DOCUMENTS))
def test_a_coverage_file_of_any_content_gives_its_missing_lines_or_none(data: bytes):
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "coverage.json"
        target.write_bytes(data)
        result = working_run._missing(target)
    assert result is None or isinstance(result, dict)
