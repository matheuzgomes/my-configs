import os
from pathlib import Path

import pytest

from quality_gates import reports, suite
from quality_gates.state import Session
from quality_gates.violation import Violation
from tests.test_suite import _second, _write, with_tests

STAMP = 1_700_000_000_000_000_000
NOT_RERUN_TEXT = "test_one failed earlier in this session and the last run did not run it: run it again and make it pass"
MORE_TEXT = "and 1 more tests fail or were not run, in tests/test_20.py"


def test_the_gate_run_is_answered_as_a_report_stamped_zero_with_its_outcomes() -> None:
    checked: dict = {
        "passed": ["tests.test_m::test_one"],
        "failed": ["tests.test_m::test_two"],
        "skipped": ["tests.test_m::test_three"],
        "ran": ["/r/tests/test_m.py"],
        "deselected": ["/r/tests/test_x.py"],
        "key": [4, [["/r", ["tests/test_m.py"]]]],
    }
    assert suite._answer(checked) == suite._Own(
        reports.Report(0, frozenset({"tests.test_m::test_one"}), frozenset({"tests.test_m::test_two"}), frozenset({"tests.test_m::test_three"})),
        frozenset({"/r/tests/test_m.py"}),
        frozenset({"/r/tests/test_x.py"}),
        frozenset({"/r"}),
    )


def test_a_gate_run_without_a_deselected_list_deselects_nothing() -> None:
    checked: dict = {"passed": ["tests.test_m::test_one"], "failed": [], "skipped": [], "ran": [], "key": [4, []]}
    assert suite._answer(checked).deselected == frozenset()


def test_a_gate_run_that_gave_no_outcomes_is_no_answer() -> None:
    assert suite._answer({}) is None


def test_a_recorded_run_counts_its_clock_and_its_outcome(plugin_data: Path) -> None:
    record = Session(clock=4)
    report = reports.Report(STAMP, frozenset({"tests.test_m::test_one"}), frozenset())
    suite._record_report(record, "/r", report, "s1")
    assert record.clock == 5
    assert record.tested == {"/r": {"at": 5, "green": True, "stamp": STAMP, "failed": [], "coverage": None}}


@pytest.mark.parametrize(
    ("mtime", "expected"),
    [
        (1_699_999_970_000_000_000, 1_699_999_970_000_000_000),
        (1_700_000_010_000_000_000, 1_700_000_010_000_000_000),
        (1_699_999_969_999_999_999, None),
        (1_700_000_010_000_000_001, None),
    ],
)
def test_a_coverage_file_is_kept_only_inside_the_run_window(plugin_data: Path, mtime: int, expected: int | None) -> None:
    report = reports.Report(STAMP, frozenset({"tests.test_m::test_one"}), frozenset())
    path = reports.coverage_path_for("s1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    os.utime(path, ns=(mtime, mtime))
    assert suite._coverage_stamp("s1", report) == expected


def test_a_persisted_output_file_that_is_gone_reads_as_empty(tmp_path: Path) -> None:
    assert suite._persisted({"persistedOutputPath": str(tmp_path / "gone.txt")}) == ""


def test_an_earlier_failure_the_last_run_did_not_rerun_owes_a_rerun(repository: Path) -> None:
    names = frozenset({"tests/test_m.py"})
    with_tests(repository)
    path = repository / "tests" / "test_m.py"
    record = Session(failures={str(repository): ["tests.test_m::test_one"]}, base={str(repository): {"tests.test_m::test_one": False}})
    check = suite._Check(record, 1, [], reports.Report(0, frozenset(), frozenset()))
    assert suite._repository(check, repository, names) == [
        Violation(str(path), 1, suite.NOT_RUN_RULE, NOT_RERUN_TEXT, "tests.test_m::test_one"),
    ]
    assert record.base == {str(repository): {"tests.test_m::test_one": False}}


def test_more_than_twenty_findings_end_with_a_more_violation_under_the_repository(repository: Path) -> None:
    files = {f"tests/test_{index:02d}.py": "def test_one():\n    assert 1\n" for index in range(21)}
    _write(repository, files)
    changed = [repository / name for name in files]
    check = suite._Check(Session(), 1, changed, reports.Report(0, frozenset(), frozenset()))
    found = suite._repository(check, repository, frozenset())
    assert len(found) == 21
    assert found[-1] == Violation(str(repository), 1, suite.NEW_RULE, MORE_TEXT, "more")


def test_a_repository_the_gate_run_did_not_cover_owes_the_missing_run(repository: Path, tmp_path: Path) -> None:
    other = _second(tmp_path, {})
    with_tests(repository)
    names = {repository: frozenset({"tests/test_m.py"}), other: frozenset()}
    record = Session(checked={"key": [0, [[str(repository), ["tests/test_m.py"]]]], "passed": ["tests.test_m::test_one"], "failed": [], "skipped": [], "ran": [str(repository / "tests" / "test_m.py")], "deselected": []})
    check = suite._Check(record, 1, [repository / "tests" / "test_m.py"], reports.Report(0, frozenset(), frozenset()))
    assert suite._with_own(check, names, "s1", judged=False) == [
        Violation(str(other), 1, suite.RULE, suite.MISSING, "change 1"),
    ]
    assert suite._with_own(check, names, "s1", judged=True) == []
