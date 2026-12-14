import os
import time
from pathlib import Path

import pytest

from quality_gates import reports, running
from quality_gates.state import Session
from test_hooks import CLEAN, edit, hook
from test_review_gate import rules

NOW = 1_000_000.0
PYTEST = "uv run pytest -q"
JUNIT = '<?xml version="1.0"?>\n<testsuites><testsuite name="pytest"><testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>\n'


@pytest.fixture(autouse=True)
def review_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")


def shell(repository: Path, command: str, *, background: bool) -> None:
    tool_input = {"command": command, "run_in_background": background}
    hook("pre-bash", {"session_id": "s1", "cwd": str(repository), "tool_use_id": "t1", "tool_input": tool_input})


def stop() -> dict | None:
    return hook("stop", {"session_id": "s1", "transcript_path": ""})


def report_written(seconds_from_now: float) -> None:
    path = reports.path_for("s1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(JUNIT, encoding="utf-8")
    later = time.time() + seconds_from_now
    os.utime(path, (later, later))


@pytest.mark.parametrize(("written", "expected"), [(None, True), (NOW - 1, True), (NOW + 1, False)])
def test_a_background_test_run_works_until_a_report_is_written_after_it_started(*, written: float | None, expected: bool):
    record = Session()
    running.test_started(record, "t1", now=NOW)
    assert running.tests_running(record, written, now=NOW + 2) is expected
    assert bool(record.testing) is expected


def test_a_background_test_run_past_the_stale_limit_is_dropped():
    record = Session()
    running.test_started(record, "t1", now=NOW - running.TEST_STALE_SECONDS - 1)
    assert not running.tests_running(record, None, now=NOW)
    assert record.testing == {}


def test_the_main_stop_waits_while_a_background_test_run_works(repository: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    shell(repository, PYTEST, background=True)
    assert stop() is None


@pytest.mark.parametrize(("command", "background"), [(PYTEST, False), ("sleep 60", True)])
def test_a_foreground_test_run_or_a_background_command_without_tests_does_not_hold_the_stop(repository: Path, command: str, *, background: bool):
    edit(repository / "src" / "m.py", None, CLEAN)
    shell(repository, command, background=background)
    assert rules(stop()) == ["design-review"]


def test_the_stop_judges_with_the_report_the_background_run_wrote(repository: Path):
    (repository / "tests").mkdir()
    (repository / "tests" / "test_a.py").write_text("def test_ok():\n    assert 0\n", encoding="utf-8")
    edit(repository / "src" / "m.py", None, CLEAN)
    shell(repository, PYTEST, background=True)
    report_written(5)
    assert rules(stop()) == ["design-review"]
