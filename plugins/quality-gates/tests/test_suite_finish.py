from collections.abc import Callable
from pathlib import Path

import pytest

from quality_gates import reports, suite, working_run
from quality_gates.state import Session
from quality_gates.violation import Violation


def _check(report: reports.Report) -> suite._Check:
    return suite._Check(Session(), 3, [], report)


@pytest.fixture
def stub_run(monkeypatch: pytest.MonkeyPatch) -> Callable[[working_run.Run | None], None]:
    def answer(result: working_run.Run | None) -> None:
        monkeypatch.setattr(suite.working_run, "run", lambda top, files: result)

    return answer


def test_finish_softens_each_hard_finding_across_repositories(tmp_path: Path) -> None:
    first = tmp_path / "one"
    second = tmp_path / "two"
    names: dict[Path, frozenset[str]] = {first: frozenset(), second: frozenset()}
    hard = Violation(str(first), 4, "tests-new-failure", "new failure", "ctx")
    result = suite._finish(_check(reports.Report(0, frozenset(), frozenset())), names, [hard])
    assert result == [Violation(str(first), 4, "tests-green", "new failure", "ctx")]


def test_finish_lists_the_internal_error_before_the_findings(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    finding = Violation(str(root), 2, "tests-green", "other", "ctx")
    check = _check(reports.Report(0, frozenset(), frozenset({suite.INTERNAL_CASE})))
    result = suite._finish(check, {root: frozenset()}, [finding])
    assert result == [Violation(str(root), 1, suite.RULE, suite.INTERNAL, "change 3"), finding]


def test_finish_owes_the_failing_message_when_a_failure_is_in_no_test_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    check = _check(reports.Report(0, frozenset(), frozenset({"tests.test_gone::test_x"})))
    result = suite._finish(check, {root: frozenset({"tests/test_a.py"})}, [])
    assert result == [Violation(str(root), 1, suite.RULE, suite.FAILING, "change 3")]


def test_execute_counts_an_unrunnable_plan_as_one_more_unable_attempt(tmp_path: Path, stub_run: Callable[[working_run.Run | None], None]) -> None:
    stub_run(None)
    top = tmp_path / "repo"
    result = suite._execute(Session(), ["k"], {top: ("tests/test_a.py",)}, {top: frozenset({"tests/test_a.py"})})
    assert result == {"key": ["k"], "unable": 1}


def test_execute_reports_a_pytest_internal_error_as_broken(tmp_path: Path, stub_run: Callable[[working_run.Run | None], None]) -> None:
    report = reports.Report(0, frozenset(), frozenset({suite.INTERNAL_CASE}))
    stub_run(working_run.Run(report, ("tests/test_a.py",), None))
    top = tmp_path / "repo"
    result = suite._execute(Session(), ["k"], {top: ("tests/test_a.py",)}, {top: frozenset({"tests/test_a.py"})})
    assert result == {"key": ["k"], "broken": True}
