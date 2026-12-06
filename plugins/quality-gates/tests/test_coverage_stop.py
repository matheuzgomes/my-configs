import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import hooks, reports, trace, working_run
from test_hooks import edit, hook, stop
from tests.inprocess import run_pytest

pytestmark = pytest.mark.usefixtures("analyzer_memo")

CALC = "def add(a, b):\n    return a + b\n"
SUB_LINES = "\n\ndef sub(a, b):\n    if a < b:\n        return b - a\n    return a - b\n"
WITH_SUB = CALC + SUB_LINES
COMMENTED_WITH_SUB = "def add(a, b):\n    # sum them\n    return a + b\n" + SUB_LINES
GUARDED_ADD = "def add(a, b):\n    if a < 0:\n        return 0\n    return a + b\n"
PASSING_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
TESTED_SUB = "from calc import add, sub\n\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\ndef test_sub():\n    assert sub(3, 1) == 2\n"
RULE = "tests-uncovered"
UNCOVERED = "calc.py: tests-uncovered"
UNCOVERED_REPLY = "calc.py:6-8: tests-uncovered: sub is covered by the next change"
LET_THROUGH = "Let through without a fix:"
LINES = "lines 6-8 ran in no test"
NOTED = "small coverage gap, noted without a block"


def command(repository: Path, text: str, stdout: str = "") -> dict:
    return {
        "session_id": "s1",
        "cwd": str(repository),
        "tool_use_id": "t1",
        "tool_name": "Bash",
        "tool_input": {"command": text},
        "tool_response": {"stdout": stdout, "stderr": ""},
    }


def git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


def run_tests(repository: Path, *, process: bool = False) -> dict | None:
    report = reports.path_for("s1")
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest_arguments = ["-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
    if process:
        subprocess.run([sys.executable, "-m", "pytest", *pytest_arguments], cwd=repository, capture_output=True, check=False)
    else:
        run_pytest(pytest_arguments, repository)
    return hook("post-bash", command(repository, "pytest -q"))


def session(plugin_data: Path) -> dict:
    return json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))


@pytest.fixture
def project(repository: Path) -> Path:
    files = {".gitignore": ".venv/\n__pycache__/\n", "calc.py": CALC, "tests/test_calc.py": PASSING_TEST, "conftest.py": ""}
    for name, text in files.items():
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    python = repository / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    (repository / ".venv" / "lib" / "python3" / "site-packages" / "pytest_cov").mkdir(parents=True)
    git(repository, "add", "-A")
    git(repository, "commit", "-qm", "base")
    return repository


def untested_sub(project: Path) -> dict | None:
    edit(project / "calc.py", CALC, WITH_SUB)
    return run_tests(project)


def test_a_new_function_no_test_calls_blocks_the_stop_and_names_its_lines(project: Path):
    untested_sub(project)
    answer = stop()
    assert answer["decision"] == "block"
    assert RULE in answer["reason"]
    assert LINES in answer["reason"]


def test_the_uncovered_rule_is_let_through_on_the_second_stop_and_traced(project: Path):
    untested_sub(project)
    assert stop()["decision"] == "block"
    answer = stop(reply=UNCOVERED_REPLY)
    assert answer is None or "decision" not in answer
    block = trace.block(project)
    assert LET_THROUGH in block
    assert UNCOVERED in block.split(LET_THROUGH, 1)[1]


def test_a_new_function_and_a_test_that_calls_it_pass_the_stop(project: Path):
    untested_sub(project)
    edit(project / "tests" / "test_calc.py", PASSING_TEST, TESTED_SUB)
    run_tests(project)
    assert stop() is None


def test_the_cached_check_answers_a_repeated_stop_without_running_the_tests_again(project: Path, plugin_data: Path):
    untested_sub(project)
    assert stop()["decision"] == "block"
    before = session(plugin_data)["covered"]
    shutil.rmtree(project / ".venv")
    answer = stop(reply="a different reply")
    after = session(plugin_data)["covered"]
    assert after["key"] == before["key"]
    assert [row[2] for row in after["found"]] == [RULE]
    assert "could not run" not in json.dumps(answer or {})


def test_without_pytest_cov_an_untested_function_passes_silently(project: Path):
    shutil.rmtree(project / ".venv" / "lib" / "python3" / "site-packages" / "pytest_cov")
    untested_sub(project)
    answer = stop()
    assert answer is None


def test_a_comment_and_an_uncovered_line_are_reported_in_the_same_stop(project: Path):
    edit(project / "calc.py", CALC, COMMENTED_WITH_SUB)
    run_tests(project)
    answer = stop()
    assert answer["decision"] == "block"
    assert "no-comments" in answer["reason"]
    assert RULE in answer["reason"]


@pytest.mark.e2e
def test_a_comment_and_an_uncovered_line_are_reported_in_the_same_stop_through_the_process(project: Path):
    edit(project / "calc.py", CALC, COMMENTED_WITH_SUB)
    run_tests(project, process=True)
    answer = stop()
    assert answer["decision"] == "block"
    assert "no-comments" in answer["reason"]
    assert RULE in answer["reason"]


def test_a_gap_of_one_added_line_does_not_block_and_is_released_and_traced(project: Path, plugin_data: Path):
    edit(project / "calc.py", CALC, GUARDED_ADD)
    run_tests(project)
    assert stop() is None
    assert any(key.endswith("\x1ftests-uncovered\x1f1 lines") for key in session(plugin_data)["released"])
    assert NOTED in trace.block(project)


def test_the_session_run_coverage_blocks_the_stop_without_the_gate_running_tests(project: Path, plugin_data: Path, runs: list[Path]):
    working_run.forget()
    edit(project / "calc.py", CALC, WITH_SUB)
    report = reports.path_for("s1")
    report.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"],
        cwd=project,
        capture_output=True,
        check=False,
    )
    coverage = reports.coverage_path_for("s1")
    coverage.write_text(json.dumps({"files": {"calc.py": {"missing_lines": [6, 7, 8]}}}), encoding="utf-8")
    hooks.run("post-bash", command(project, "pytest -q"))
    answer = hooks.run("stop", {"session_id": "s1", "transcript_path": "", "last_assistant_message": ""})
    assert answer["decision"] == "block"
    assert RULE in answer["reason"]
    assert LINES in answer["reason"]
    assert runs == []


STOP = {"session_id": "s1", "transcript_path": "", "last_assistant_message": ""}


def _pytest_with_coverage(repository: Path, missing: list[int]) -> None:
    report = reports.path_for("s1")
    report.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"],
        cwd=repository,
        capture_output=True,
        check=False,
    )
    reports.coverage_path_for("s1").write_text(json.dumps({"files": {"calc.py": {"missing_lines": missing}}}), encoding="utf-8")
    hooks.run("post-bash", command(repository, "pytest -q"))


def test_a_later_run_that_covers_the_lines_clears_the_stale_uncovered_block(project: Path, plugin_data: Path):
    working_run.forget()
    edit(project / "calc.py", CALC, WITH_SUB)
    _pytest_with_coverage(project, [6, 7, 8])
    first = hooks.run("stop", STOP)
    assert RULE in first["reason"]
    _pytest_with_coverage(project, [])
    second = hooks.run("stop", STOP)
    assert second is None or RULE not in second.get("reason", "")


def test_a_pytest_that_refuses_the_coverage_options_turns_them_off_and_asks_to_run_again(project: Path, plugin_data: Path):
    answer = hooks.run("post-bash", command(project, "pytest -q", "error: unrecognized arguments: --cov"))
    assert answer["decision"] == "block"
    assert answer["reason"] == hooks.COVERAGE_OFF
    assert reports.coverage_off_path("s1").is_file()
