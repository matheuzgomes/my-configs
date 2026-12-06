from pathlib import Path

import pytest

from quality_gates import reports
from quality_gates.reports import _Collector

CASE = "testcase"
PASSED = "passed"
FAILED = "failed"


@pytest.mark.parametrize(
    ("attributes", "key"),
    [
        ({"name": "t"}, "::t"),
        ({"classname": "m"}, "m::"),
    ],
)
def test_a_testcase_missing_an_attribute_is_keyed_by_an_empty_string(attributes: dict[str, str], key: str):
    collector = _Collector()
    collector.start(CASE, attributes)
    assert collector.outcomes == {key: PASSED}


@pytest.mark.parametrize(
    ("child", "outcome"),
    [
        pytest.param("system-out", PASSED, id="test_a_child_element_inside_a_passing_testcase_keeps_it_passed"),
        pytest.param("failure", FAILED, id="test_a_failure_inside_a_testcase_marks_it_failed"),
    ],
)
def test_a_child_element_inside_a_testcase_sets_its_outcome(child: str, outcome: str) -> None:
    collector = _Collector()
    collector.start(CASE, {"classname": "m", "name": "t"})
    collector.start(child, {})
    assert collector.outcomes == {"m::t": outcome}


def test_after_its_end_a_testcase_takes_no_later_outcome():
    collector = _Collector()
    collector.start(CASE, {"classname": "m", "name": "t"})
    collector.end(CASE)
    assert collector.current == ""
    collector.start("failure", {})
    assert collector.outcomes == {"m::t": PASSED}


def test_the_coverage_data_and_off_files_sit_in_the_reports_folder(plugin_data: Path):
    assert reports.coverage_data_path_for("s") == plugin_data / "reports" / "s.coverage"
    assert reports.coverage_off_path("s") == plugin_data / "reports" / "s.coverage.off"


def test_coverage_off_marks_the_session_when_the_reports_folder_exists(plugin_data: Path):
    (plugin_data / "reports").mkdir(parents=True)
    reports.coverage_off("s")
    assert reports.coverage_off_path("s").is_file()
