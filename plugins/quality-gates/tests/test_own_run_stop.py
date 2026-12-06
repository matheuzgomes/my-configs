import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import hooks, state
from tests.support import hook

pytestmark = pytest.mark.usefixtures("analyzer_memo")

CALC = "def add(a, b):\n    return a + b\n"
SWAPPED = "def add(a, b):\n    return b + a\n"
BROKEN = "def add(a, b):\n    return a - b\n"
WITH_SUB = CALC + "\n\ndef sub(a, b):\n    difference = a - b\n    checked = difference\n    return checked\n"
PASSING_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
CASE = "tests.test_calc::test_add"


def edit(path: Path, before: str, after: str) -> dict | None:
    path.write_text(after, encoding="utf-8")
    payload = {
        "session_id": "s1",
        "tool_name": "Write",
        "tool_input": {"file_path": str(path), "content": after},
        "tool_response": {"filePath": str(path), "originalFile": before},
    }
    return hook("post-edit", payload)


def stop() -> dict | None:
    return hook("stop", {"session_id": "s1", "transcript_path": "", "last_assistant_message": ""})


def stop_in_process() -> dict | None:
    return hooks.run("stop", {"session_id": "s1", "transcript_path": "", "last_assistant_message": ""})


def git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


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


def test_a_code_change_that_keeps_the_tests_passing_is_checked_by_the_stop_run(project: Path) -> None:
    edit(project / "calc.py", CALC, SWAPPED)
    edit(project / "tests" / "test_calc.py", PASSING_TEST, PASSING_TEST + "\n")
    answer = stop()
    assert answer is None or "decision" not in answer
    with state.session("s1") as record:
        assert CASE in record.checked["passed"]


def test_a_code_change_that_breaks_a_test_is_blocked_by_the_failure_rule(project: Path) -> None:
    edit(project / "calc.py", CALC, BROKEN)
    edit(project / "tests" / "test_calc.py", PASSING_TEST, PASSING_TEST + "\n")
    answer = stop()
    assert answer["decision"] == "block"
    assert "tests-new-failure" in answer["reason"]


def test_an_uncovered_change_blocks_and_pytest_runs_once_for_both_gates(project: Path, runs: list[Path]) -> None:
    edit(project / "calc.py", CALC, WITH_SUB)
    edit(project / "tests" / "test_calc.py", PASSING_TEST, PASSING_TEST + "\n")
    answer = stop_in_process()
    assert answer["decision"] == "block"
    assert "tests-uncovered" in answer["reason"]
    assert len(runs) == 1
