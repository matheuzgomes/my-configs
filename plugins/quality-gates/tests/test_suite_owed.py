from pathlib import Path

import pytest

from quality_gates import reports, suite, working_run
from quality_gates.state import MAIN, Session
from tests.test_suite import ADD, CASE, SESSION, rules, with_tests

TEST_ONE = "tests.test_m::test_one"
TEST_TWO = "tests.test_m::test_two"
GONE = "tests.test_gone::test_x"
KEY = "repo"
FAILURE = '<failure message="failed"/>'
REPORT = '<?xml version="1.0" encoding="utf-8"?>\n<testsuites><testsuite name="pytest" tests="2">{cases}</testsuite></testsuites>\n'


def _case(case: str, failure: str = "") -> str:
    classname, _, name = case.partition("::")
    return f'<testcase classname="{classname}" name="{name}">{failure}</testcase>'


def _passing(case: str) -> str:
    return _case(case)


def _failing(case: str) -> str:
    return _case(case, FAILURE)


def _save_report(path: Path, *cases: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(cases="".join(cases)), encoding="utf-8")
    return path.stat().st_mtime_ns


def test_an_edited_file_is_judged_against_its_saved_original(repository: Path) -> None:
    record = Session()
    record.originals[str(repository / "src" / "calc.py")] = ADD
    assert suite._before(record, repository, "src/calc.py") == ADD


def test_a_run_without_a_session_id_is_recorded_from_the_report_of_the_empty_session() -> None:
    stamp = _save_report(reports.path_for(""), _passing(CASE))
    record = Session()
    suite.record_run(record, {"tool_input": {"command": "pytest -q"}})
    assert record.tested == {"": {"at": 1, "green": True, "stamp": stamp, "failed": [], "coverage": None}}


def test_a_green_run_without_a_session_id_settles_the_last_change(repository: Path) -> None:
    path = with_tests(repository)
    record = Session()
    record.changed_by(MAIN, [str(repository)])
    _save_report(reports.path_for(""), _passing(CASE))
    suite.record_run(record, {"tool_input": {"command": "pytest -q"}})
    assert suite.owed(record, MAIN, [path]) == []


def test_a_run_at_the_clock_of_the_last_change_is_not_a_run_after_it(repository: Path) -> None:
    path = with_tests(repository)
    record = Session()
    record.changed_by(MAIN, [str(repository)])
    record.tested[str(repository)] = {"at": record.clock, "green": True, "stamp": None}
    assert rules(record, MAIN, [path]) == [suite.MISSING]


def test_a_report_of_the_clock_of_the_last_change_is_not_judged(repository: Path) -> None:
    path = with_tests(repository)
    record = Session()
    record.changed_by(MAIN, [str(repository)])
    stamp = _save_report(reports.run_path_for("", str(repository)), _passing(GONE))
    record.tested[str(repository)] = {"at": record.clock, "green": True, "stamp": stamp}
    assert rules(record, MAIN, [path]) == [suite.MISSING]


def test_a_report_whose_stamp_moved_is_not_the_run_report() -> None:
    stamp = _save_report(reports.run_path_for(SESSION, KEY), _passing(GONE))
    assert suite._report(SESSION, KEY, stamp + 1) is None


def test_every_case_of_the_kept_report_is_planned_whatever_its_outcome() -> None:
    _save_report(reports.run_path_for(SESSION, KEY), _passing(TEST_ONE), _failing(TEST_TWO))
    assert suite._reported_cases(SESSION, KEY) == [TEST_ONE, TEST_TWO]


def test_a_failure_earlier_in_the_session_is_a_gap_of_its_repository() -> None:
    record = Session()
    record.failures[KEY] = [TEST_ONE]
    check = suite._Check(record, 0, [], reports.Report(0, frozenset(), frozenset()))
    assert suite._gaps(check, {Path(KEY): frozenset({"tests/test_m.py"})}) is True


def test_a_collection_error_keeps_its_file_out_of_the_collected_files() -> None:
    run = working_run.Run(reports.Report(0, frozenset(), frozenset({"::tests.test_m"})), ("tests/test_m.py", "tests/test_b.py"), None)
    assert suite._collected(frozenset({"tests/test_m.py", "tests/test_b.py"}), run) == ["tests/test_b.py"]


def _stub_execute(record: Session, key: list, plans: dict, names: dict) -> dict:
    return {"passed": [], "failed": [], "skipped": [], "ran": [], "key": key}


def test_the_gates_own_run_is_made_when_no_unable_count_is_kept(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with_tests(repository)
    test_file = repository / "tests" / "test_m.py"
    record = Session()
    record.changed_by(MAIN, [str(repository)])
    monkeypatch.setattr(suite, "MAX_UNABLE", 1)
    monkeypatch.setattr(suite, "_execute", _stub_execute)
    assert suite._own_run(record, {repository: frozenset()}, [test_file], "") is not None
