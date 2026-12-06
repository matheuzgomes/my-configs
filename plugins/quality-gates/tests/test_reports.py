import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from quality_gates import environment, reports, suite, tools
from quality_gates.state import MAIN, Session
from tests.inprocess import run_pytest
from tests.test_state import JSON_DOCUMENTS

SESSION = "session-1"
MODULE = "tests/test_a.py"

PASSING = """\
def test_ok():
    assert len("abc") == 3
"""

FAILING = """\
def test_no():
    assert len("abc") == 2
"""

SETUP_ERROR = """\
import pytest


@pytest.fixture
def broken():
    raise RuntimeError("setup failed")


def test_uses_broken(broken):
    assert broken is None
"""

SKIPPED = """\
import pytest


@pytest.mark.skip(reason="not yet")
def test_skipped():
    assert len("abc") == 2


def test_kept():
    assert len("abcd") == 4
"""

CLASSED = """\
class TestThing:
    def test_ok(self):
        assert sum([1, 2]) == 3
"""

PARAMETRIZED = """\
import pytest


@pytest.mark.parametrize("n", [1])
def test_ok(n):
    assert n == 1
"""

TIMESTAMPED_JUNIT = '<?xml version="1.0"?>\n<testsuites><testsuite name="pytest" timestamp="2026-12-02T10:00:00+00:00"><testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>\n'
UNTIMED_JUNIT = '<?xml version="1.0"?>\n<testsuites><testsuite name="pytest"><testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>\n'
DOCTYPE_DOCUMENT = b'<?xml version="1.0"?>\n<!DOCTYPE testsuites SYSTEM "x.dtd">\n<testsuites/>\n'
ENTITY_DOCUMENT = b'<?xml version="1.0"?>\n<!DOCTYPE testsuites [<!ENTITY boom "x">]>\n<testsuites/>\n'


def run_module(root: Path, source: str, report: Path, *, process: bool = False) -> reports.Report | None:
    module = root / MODULE
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(source, encoding="utf-8")
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest_arguments = ["-q", "-p", "no:cacheprovider", f"--junitxml={report}", MODULE]
    if process:
        subprocess.run([sys.executable, "-m", "pytest", *pytest_arguments], cwd=root, check=False)
    else:
        run_pytest(pytest_arguments, root)
    return reports.read(report)


SHELLS = [
    pytest.param("sh", id="sh"),
    pytest.param("zsh", id="zsh", marks=pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh is not installed")),
]


def run_export(addopts: str | None, folder: Path, shell: str = "sh", times: int = 1, name: str = "PYTEST_ADDOPTS") -> str:
    env = {key: value for key, value in os.environ.items() if key not in ("PYTEST_ADDOPTS", "PWD")}
    env["PWD"] = str(folder)
    if addopts is not None:
        env["PYTEST_ADDOPTS"] = addopts
    line = reports.export_line(SESSION) * times + f'printf %s "${name}"'
    result = subprocess.run([shell, "-c", line], cwd=folder, env=env, capture_output=True, text=True, check=True)
    return result.stdout


def make_venv_with_pytest_cov(folder: Path) -> None:
    (folder / ".venv" / "lib" / "python3.13" / "site-packages" / "pytest_cov").mkdir(parents=True)


def write_coverage(text: str) -> int:
    path = reports.coverage_path_for(SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path.stat().st_mtime_ns


def test_a_passing_test_is_listed_as_passed(tmp_path: Path):
    report = run_module(tmp_path, PASSING, tmp_path / "report.xml")

    assert report is not None
    assert report.passed == frozenset({"tests.test_a::test_ok"})


@pytest.mark.e2e
def test_a_passing_test_is_listed_as_passed_through_the_process(tmp_path: Path):
    report = run_module(tmp_path, PASSING, tmp_path / "report.xml", process=True)

    assert report is not None
    assert report.passed == frozenset({"tests.test_a::test_ok"})


def test_a_failing_assertion_is_listed_as_failed(tmp_path: Path):
    report = run_module(tmp_path, FAILING, tmp_path / "report.xml")

    assert report is not None
    assert report.failed == frozenset({"tests.test_a::test_no"})


def test_a_fixture_setup_error_is_listed_as_failed(tmp_path: Path):
    report = run_module(tmp_path, SETUP_ERROR, tmp_path / "report.xml")

    assert report is not None
    assert report.failed == frozenset({"tests.test_a::test_uses_broken"})


def test_a_skipped_test_is_in_neither_set(tmp_path: Path):
    report = run_module(tmp_path, SKIPPED, tmp_path / "report.xml")

    assert report is not None
    assert report.skipped == frozenset({"tests.test_a::test_skipped"})
    assert report.passed == frozenset({"tests.test_a::test_kept"})
    assert report.failed == frozenset()


def test_a_test_in_a_class_carries_the_class_in_its_name(tmp_path: Path):
    report = run_module(tmp_path, CLASSED, tmp_path / "report.xml")

    assert report is not None
    assert report.passed == frozenset({"tests.test_a.TestThing::test_ok"})


def test_a_parametrized_test_keeps_its_parameter_id(tmp_path: Path):
    report = run_module(tmp_path, PARAMETRIZED, tmp_path / "report.xml")

    assert report is not None
    assert report.passed == frozenset({"tests.test_a::test_ok[1]"})


def test_a_missing_file_reads_as_none(tmp_path: Path):
    assert reports.read(tmp_path / "absent.xml") is None


@pytest.mark.parametrize(
    "document",
    [
        pytest.param(b"not xml at all", id="test_a_file_that_is_not_xml_reads_as_none"),
        pytest.param(DOCTYPE_DOCUMENT, id="doctype"),
        pytest.param(ENTITY_DOCUMENT, id="entity"),
    ],
)
def test_a_document_that_is_not_plain_xml_reads_as_none(tmp_path: Path, document: bytes) -> None:
    report = tmp_path / "report.xml"
    report.write_bytes(document)

    assert reports.read(report) is None


@pytest.mark.parametrize(
    ("stamp_of", "returns_report"),
    [
        pytest.param(lambda stamp: 0, True, id="test_fresh_returns_the_report_when_the_stamp_differs"),
        pytest.param(lambda stamp: stamp - 1, True, id="test_fresh_returns_the_report_when_the_stamp_is_older_than_the_file"),
        pytest.param(lambda stamp: stamp, False, id="test_fresh_returns_none_when_the_stamp_equals_the_report_stamp"),
    ],
)
def test_fresh_returns_the_report_only_when_the_stamp_differs(
    tmp_path: Path, stamp_of: Callable[[int], int], *, returns_report: bool
) -> None:
    written = run_module(tmp_path, PASSING, reports.path_for(SESSION))

    assert written is not None
    assert reports.fresh(SESSION, stamp_of(written.stamp)) == (written if returns_report else None)


def test_fresh_returns_none_when_the_stamp_equals_the_report_stamp_without_parsing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    written = run_module(tmp_path, PASSING, reports.path_for(SESSION))
    assert written is not None

    def refuse(_data: bytes) -> None:
        raise AssertionError("an unchanged report was parsed")

    monkeypatch.setattr(reports, "_outcomes", refuse)
    assert reports.fresh(SESSION, written.stamp) is None


def test_fresh_returns_none_for_an_unchanged_file_that_is_not_xml():
    path = reports.path_for(SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not xml at all")
    assert reports.fresh(SESSION, path.stat().st_mtime_ns) is None


def test_fresh_returns_none_when_the_session_has_no_report():
    assert reports.fresh(SESSION, None) is None


def test_read_gives_the_start_of_the_run_from_the_testsuite_timestamp(tmp_path: Path):
    path = tmp_path / "report.xml"
    path.write_text(TIMESTAMPED_JUNIT, encoding="utf-8")
    report = reports.read(path)
    assert report is not None
    assert report.started == datetime(2026, 12, 2, 10, 0, tzinfo=UTC).timestamp()


def test_read_gives_no_start_when_the_testsuite_has_no_timestamp(tmp_path: Path):
    path = tmp_path / "report.xml"
    path.write_text(UNTIMED_JUNIT, encoding="utf-8")
    report = reports.read(path)
    assert report is not None
    assert report.started is None


@pytest.mark.parametrize(
    ("addopts", "kept"),
    [
        pytest.param(None, "", id="test_export_line_adds_the_report_option_when_no_addopts_is_set"),
        pytest.param("-x", "-x", id="test_export_line_keeps_existing_addopts_and_adds_the_report_option"),
    ],
)
def test_export_line_keeps_the_addopts_and_adds_the_report_option(tmp_path: Path, addopts: str | None, kept: str) -> None:
    assert run_export(addopts, tmp_path) == f"{kept} --junitxml={reports.path_for(SESSION)}"


def test_export_line_leaves_addopts_alone_when_a_junitxml_option_is_already_set(tmp_path: Path):
    assert run_export("--junitxml=other.xml", tmp_path) == "--junitxml=other.xml"


def test_export_line_names_the_coverage_report_quoted_and_sets_the_engine_only_as_a_default():
    line = reports.export_line(SESSION)
    assert shlex.quote(f"--cov-report=json:{reports.coverage_path_for(SESSION)}") in line
    assert 'COVERAGE_CORE="${COVERAGE_CORE:-sysmon}"' in line


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_adds_the_coverage_options_where_pytest_cov_is_installed(tmp_path: Path, shell: str):
    make_venv_with_pytest_cov(tmp_path)
    options = run_export(None, tmp_path, shell).split()
    assert "--cov" in options
    assert f"--cov-report=json:{reports.coverage_path_for(SESSION)}" in options


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_adds_no_coverage_option_without_pytest_cov(tmp_path: Path, shell: str):
    assert "--cov" not in run_export(None, tmp_path, shell).split()


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_twice_adds_the_coverage_options_once(tmp_path: Path, shell: str):
    make_venv_with_pytest_cov(tmp_path)
    options = run_export(None, tmp_path, shell, times=2).split()
    assert options.count("--cov") == 1
    assert sum(option.startswith("--cov-report=json:") for option in options) == 1


def test_session_coverage_gives_the_missing_lines_when_the_stamp_matches():
    stamp = write_coverage(json.dumps({"files": {"calc.py": {"missing_lines": [6, 7]}}}))
    assert reports.session_coverage(SESSION, stamp) == {"calc.py": {6, 7}}


@pytest.mark.parametrize(
    "stamp_of",
    [
        pytest.param(lambda stamp: stamp - 1, id="test_session_coverage_gives_none_when_the_stamp_is_another_one"),
        pytest.param(lambda stamp: None, id="test_session_coverage_gives_none_without_a_stamp"),
    ],
)
def test_session_coverage_gives_none_when_the_stamp_is_not_the_report_one(stamp_of: Callable[[int], int | None]) -> None:
    stamp = write_coverage(json.dumps({"files": {"calc.py": {"missing_lines": [6]}}}))
    assert reports.session_coverage(SESSION, stamp_of(stamp)) is None


def test_session_coverage_gives_none_for_a_file_that_is_not_json():
    stamp = write_coverage("not json at all")
    assert reports.session_coverage(SESSION, stamp) is None


def test_path_for_replaces_unsafe_characters_so_the_report_stays_in_the_folder(plugin_data: Path):
    assert reports.path_for("../x") == plugin_data / "reports" / "___x.xml"


@pytest.mark.parametrize(
    ("existing", "kept"),
    [
        pytest.param(None, "", id="test_a_session_start_appends_the_export_line_for_its_session"),
        pytest.param("export KEPT=1\n", "export KEPT=1\n", id="test_announce_keeps_the_text_already_in_the_environment_file"),
    ],
)
def test_announce_appends_the_export_line_after_the_text_already_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: str | None, kept: str
) -> None:
    env_file = tmp_path / "env.sh"
    if existing is not None:
        env_file.write_text(existing, encoding="utf-8")
    monkeypatch.setenv(reports.ENV_FILE, str(env_file))
    reports.announce({"hook_event_name": "SessionStart", "session_id": SESSION})
    assert env_file.read_text(encoding="utf-8") == kept + reports.export_line(SESSION)


def test_announce_writes_to_the_environment_file_of_the_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(reports.ENV_FILE, raising=False)
    env_file = tmp_path / "env"
    with environment.use({"CLAUDE_ENV_FILE": str(env_file)}, "/"):
        reports.announce({"hook_event_name": "SessionStart", "session_id": SESSION})
        expected = reports.export_line(SESSION)
    assert env_file.read_text(encoding="utf-8") == expected


def test_a_subagent_start_writes_nothing_to_the_environment_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env_file = tmp_path / "env.sh"
    monkeypatch.setenv(reports.ENV_FILE, str(env_file))
    reports.announce({"hook_event_name": "SubagentStart", "session_id": SESSION})
    assert not env_file.exists()


def test_without_an_environment_file_announce_writes_nothing_and_does_not_raise(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(reports.ENV_FILE, raising=False)
    reports.announce({"hook_event_name": "SessionStart", "session_id": SESSION})
    assert list(tmp_path.iterdir()) == []


def test_an_environment_file_under_a_regular_file_is_recorded_as_a_skipped_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    blocker = tmp_path / "blocker"
    blocker.write_text("regular file", encoding="utf-8")
    monkeypatch.setenv(reports.ENV_FILE, str(blocker / "env.sh"))
    reports.announce({"hook_event_name": "SessionStart", "session_id": SESSION})
    assert reports.CHECK in tools.skipped()


@pytest.mark.parametrize(
    ("under", "over", "expected"),
    [
        pytest.param(
            reports.Report(1, frozenset({"m::test_a"}), frozenset()),
            reports.Report(2, frozenset(), frozenset({"m::test_a"})),
            reports.Report(2, frozenset(), frozenset({"m::test_a"})),
            id="test_an_overlay_keeps_the_over_outcome_when_a_case_passed_under_and_failed_over",
        ),
        pytest.param(
            reports.Report(1, frozenset(), frozenset({"m::test_a"})),
            reports.Report(2, frozenset({"m::test_a"}), frozenset()),
            reports.Report(2, frozenset({"m::test_a"}), frozenset()),
            id="test_an_overlay_keeps_the_over_outcome_when_a_case_failed_under_and_passed_over",
        ),
    ],
)
def test_an_overlay_keeps_the_over_outcome_of_a_case_in_both(
    under: reports.Report, over: reports.Report, expected: reports.Report
) -> None:
    assert reports.overlay(under, over) == expected


def test_an_overlay_keeps_a_case_that_only_the_under_report_has():
    under = reports.Report(1, frozenset({"m::test_a"}), frozenset({"m::test_b"}), frozenset({"m::test_c"}))
    over = reports.Report(2, frozenset(), frozenset())
    merged = reports.overlay(under, over)
    assert merged == reports.Report(2, frozenset({"m::test_a"}), frozenset({"m::test_b"}), frozenset({"m::test_c"}))


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_adds_no_coverage_option_once_the_session_turned_them_off(tmp_path: Path, shell: str):
    make_venv_with_pytest_cov(tmp_path)
    reports.coverage_off(SESSION)
    assert "--cov" not in run_export(None, tmp_path, shell).split()


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_adds_no_coverage_option_for_a_virtualenv_on_python_311(tmp_path: Path, shell: str):
    (tmp_path / ".venv" / "lib" / "python3.11" / "site-packages" / "pytest_cov").mkdir(parents=True)
    assert "--cov" not in run_export(None, tmp_path, shell).split()


@pytest.mark.parametrize("shell", SHELLS)
def test_sourcing_the_export_names_the_coverage_data_file_outside_the_repository(tmp_path: Path, shell: str):
    make_venv_with_pytest_cov(tmp_path)
    assert run_export(None, tmp_path, shell, name="COVERAGE_FILE") == str(reports.coverage_data_path_for(SESSION))


def test_coverage_off_creates_the_marker_with_its_parents(plugin_data: Path):
    reports.coverage_off(SESSION)
    assert reports.coverage_off_path(SESSION).is_file()


@pytest.mark.parametrize(("run_at", "expected"), [(7, None), (8, {"calc.py": {6}})])
def test_the_session_coverage_counts_only_a_run_after_the_last_change(tmp_path: Path, run_at: int, expected: dict | None):
    stamp = write_coverage(json.dumps({"files": {"calc.py": {"missing_lines": [6]}}}))
    record = Session(edited_in={str(tmp_path): {MAIN: 7}}, tested={str(tmp_path): {"at": run_at, "green": True, "coverage": stamp}})
    assert suite.session_coverage(record, MAIN, SESSION, tmp_path) == expected


@settings(max_examples=200)
@given(st.one_of(st.binary(), JSON_DOCUMENTS))
def test_a_session_coverage_file_of_any_content_gives_its_missing_lines_or_none(data: bytes):
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "coverage.json"
        target.write_bytes(data)
        stamp = target.stat().st_mtime_ns
        with patch.object(reports, "coverage_path_for", return_value=target):
            result = reports.session_coverage(SESSION, stamp)
    assert result is None or isinstance(result, dict)


def test_announce_appends_the_utf8_bytes_of_a_line_with_non_ascii_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env_file = tmp_path / "env.sh"
    monkeypatch.setenv(reports.ENV_FILE, str(env_file))
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "café"))
    reports.announce({"hook_event_name": "SessionStart", "session_id": SESSION})
    expected = reports.export_line(SESSION)
    assert "café" in expected
    assert env_file.read_bytes() == expected.encode("utf-8")
