import contextvars
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from quality_gates import baseline, reports, working_run
from quality_gates.working_run import Run

TEST_X = "def test_x():\n    assert True\n"
SLOW_ONLY = "import pytest\n\n\n@pytest.mark.slow\ndef test_slow():\n    assert True\n"
PYTEST_INI = '[pytest]\naddopts = -m "not slow"\nmarkers =\n    slow: needs a service\n'
PYTHON = Path("python-under-test")
TESTS_X = ("tests/test_x.py",)
CASE_X = "tests.test_x::test_x"
CASE_SLOW = "tests.test_x::test_slow"
EMPTY = reports.Report(0, frozenset(), frozenset())
PASSED_X = reports.Report(0, frozenset({CASE_X}), frozenset())
REAL_RUN_PYTEST = baseline._run_pytest


@pytest.fixture
def repo(repository: Path) -> Path:
    (repository / "tests").mkdir()
    (repository / "tests" / "test_x.py").write_text(TEST_X, encoding="utf-8")
    return repository


@pytest.fixture
def slow_repo(repository: Path) -> Path:
    (repository / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")
    (repository / "tests").mkdir()
    (repository / "tests" / "test_x.py").write_text(SLOW_ONLY, encoding="utf-8")
    return repository


def _record(monkeypatch: pytest.MonkeyPatch, report: reports.Report, coverage: dict[str, list[int]] | None = None) -> dict[str, object]:
    seen: dict[str, object] = {}

    def fake(python: Path, folder: Path, report_path: Path, arguments: Sequence[str], timeout: float = baseline.TIMEOUT) -> reports.Report:
        seen.update(python=python, folder=folder, report=report_path, arguments=tuple(arguments), timeout=timeout)
        if coverage is not None:
            files = {name: {"missing_lines": lines} for name, lines in coverage.items()}
            (report_path.parent / "coverage.json").write_text(json.dumps({"files": files}), encoding="utf-8")
        return report

    monkeypatch.setattr(baseline, "run_tests", fake)
    return seen


def _counting_compute(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def compute(top: Path, tests: tuple[str, ...]) -> Run | None:
        calls.append(tests)
        return Run(EMPTY, tests, None)

    monkeypatch.setattr(working_run, "_compute", compute)
    return calls


def test_a_repeated_run_of_the_same_tests_is_answered_from_the_memo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls = _counting_compute(monkeypatch)

    def twice() -> None:
        working_run.run(tmp_path, ("tests/test_a.py",))
        working_run.run(tmp_path, ("tests/test_a.py",))

    contextvars.Context().run(twice)
    assert calls == [("tests/test_a.py",)]


def test_a_run_of_other_tests_is_not_answered_from_the_memo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls = _counting_compute(monkeypatch)
    working_run.run(tmp_path, ("tests/test_a.py",))
    result = working_run.run(tmp_path, ("tests/test_b.py",))
    assert calls == [("tests/test_a.py",), ("tests/test_b.py",)]
    assert result == Run(EMPTY, ("tests/test_b.py",), None)


def test_no_present_test_file_gives_an_empty_run_without_a_pytest_run(repo: Path, tmp_path: Path):
    result = working_run._run_in(PYTHON, repo, tmp_path / "work", ("tests/missing.py",))
    assert result == Run(EMPTY, (), None)


def test_the_run_on_a_copy_gives_the_report_of_the_test_file_it_holds(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _record(monkeypatch, PASSED_X)
    result = working_run._run_in(PYTHON, repo, tmp_path / "work", TESTS_X)
    assert result == Run(PASSED_X, TESTS_X, None, frozenset())


@pytest.fixture
def subprocess_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(baseline, "_run_pytest", REAL_RUN_PYTEST)


def test_the_run_on_a_copy_reports_the_real_outcome_of_the_file(repo: Path, tmp_path: Path, subprocess_pytest: None):
    result = working_run._run_in(Path(sys.executable), repo, tmp_path / "work", TESTS_X)
    assert result is not None
    assert (result.report.passed, result.report.failed, result.files) == (frozenset({CASE_X}), frozenset(), TESTS_X)


def test_a_run_past_the_timeout_gives_no_report(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, subprocess_pytest: None):
    (repo / "tests" / "test_x.py").write_text("import time\n\n\ndef test_x():\n    time.sleep(2)\n", encoding="utf-8")
    monkeypatch.setattr(working_run, "TIMEOUT", 1)
    assert working_run._run_in(Path(sys.executable), repo, tmp_path / "work", TESTS_X) is None


def test_the_coverage_json_is_written_beside_the_report_and_read_back(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(working_run, "measures_coverage", lambda top: True)
    seen = _record(monkeypatch, PASSED_X, {"tests/test_x.py": [3]})
    work = tmp_path / "work"
    result = working_run._run_in(PYTHON, repo, work, TESTS_X)
    assert seen["arguments"] == ("--cov", "--cov-report=", f"--cov-report=json:{work / 'coverage.json'}", "--cov-fail-under=0", *TESTS_X)
    assert result == Run(PASSED_X, TESTS_X, {"tests/test_x.py": {3}}, frozenset())


def test_missing_lines_are_not_read_when_coverage_is_not_measured(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _record(monkeypatch, PASSED_X, {"tests/test_x.py": [3]})
    result = working_run._run_in(PYTHON, repo, tmp_path / "work", TESTS_X)
    assert result == Run(PASSED_X, TESTS_X, None, frozenset())


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        pytest.param(reports.Report(0, frozenset({CASE_SLOW}), frozenset()), frozenset(), id="passed"),
        pytest.param(reports.Report(0, frozenset(), frozenset({CASE_SLOW})), frozenset(), id="failed"),
        pytest.param(reports.Report(0, frozenset(), frozenset(), frozenset({CASE_SLOW})), frozenset(), id="skipped"),
        pytest.param(EMPTY, frozenset({"tests/test_x.py"}), id="none"),
    ],
)
def test_a_file_the_run_reports_no_case_of_is_deselected_only_when_pytest_deselects_it(
    slow_repo: Path, report: reports.Report, expected: frozenset[str]
):
    result = working_run._deselected(slow_repo, Path(sys.executable), slow_repo, TESTS_X, report)
    assert result == expected
