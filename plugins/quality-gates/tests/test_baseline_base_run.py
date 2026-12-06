import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from quality_gates import baseline

ADD = "def add(a, b):\n    return a + b\n"
PASSING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
BROKEN_CONFTEST = "import module_that_does_not_exist\n"
CASE = "tests.test_calc::test_add"
FILE = "tests/test_calc.py"

Call = tuple[Path, Path, Path, Sequence[str], float]
Reply = Callable[[Path, Path], subprocess.CompletedProcess[str] | None]


class Recorder:
    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.reply: Reply = _completed


def _completed(folder: Path, report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["pytest"], 0, "", "")


def _no_result(folder: Path, report: Path) -> None:
    return None


def _broken_conftest(folder: Path, report: Path) -> subprocess.CompletedProcess[str]:
    stderr = f"ImportError while loading conftest '{folder / 'tests' / 'conftest.py'}'.\n"
    return subprocess.CompletedProcess(["pytest"], 4, "", stderr)


def _git(repo: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    state = Recorder()

    def run_pytest(python: Path, folder: Path, report: Path, arguments: Sequence[str], timeout: float = baseline.TIMEOUT) -> subprocess.CompletedProcess[str] | None:
        state.calls.append((python, folder, report, arguments, timeout))
        return state.reply(folder, report)

    monkeypatch.setattr(baseline, "_run_pytest", run_pytest)
    return state


@pytest.fixture
def base_project(repository: Path) -> Path:
    files = {"calc.py": ADD, FILE: PASSING, "conftest.py": "", "tests/conftest.py": BROKEN_CONFTEST}
    (repository / ".gitignore").write_text(".venv/\n*.log\n", encoding="utf-8")
    for name, text in files.items():
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repository, "add", "-A")
    _git(repository, "commit", "-qm", "base")
    python = repository / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    return repository


def test_run_tests_hands_its_arguments_and_the_timeout_to_run_pytest(repository: Path, recorder: Recorder):
    python = repository / ".venv" / "bin" / "python"
    folder = repository / "base"
    report = repository / "report.xml"
    assert baseline.run_tests(python, folder, report, [FILE], timeout=7) is None
    assert recorder.calls == [(python, folder, report, [FILE], 7)]


def test_a_base_run_uses_the_venv_python_in_a_folder_named_base(base_project: Path, recorder: Recorder):
    assert baseline._base_answers(base_project, [CASE], {}) is None
    python, folder, _report, arguments, timeout = recorder.calls[0]
    assert python == base_project / ".venv" / "bin" / "python"
    assert folder.name == "base"
    assert arguments == [FILE]
    assert timeout == baseline.TIMEOUT


def test_a_broken_base_conftest_gives_the_answer_of_its_folder(base_project: Path, recorder: Recorder):
    recorder.reply = _broken_conftest
    assert baseline._base_answers(base_project, [CASE], {}) == {CASE: True}


def test_a_base_run_without_answers_counts_one_unable_run(base_project: Path, recorder: Recorder):
    recorder.reply = _no_result
    unable: dict[str, int] = {}
    assert baseline.old_failures(base_project, {CASE}, {}, {}, unable) is None
    assert unable == {str(base_project): 1}


def _passing_report(folder: Path, report: Path) -> subprocess.CompletedProcess[str]:
    report.write_text('<testsuites><testsuite name="pytest"><testcase classname="tests.test_calc" name="test_add"/></testsuite></testsuites>', encoding="utf-8")
    return subprocess.CompletedProcess(["pytest"], 0, "", "")


def test_a_base_run_is_made_when_no_base_run_has_failed_yet(base_project: Path, recorder: Recorder, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(baseline, "MAX_UNABLE", 1)
    recorder.reply = _passing_report
    assert baseline.old_failures(base_project, {CASE}, {}, {}, {}) is not None
    assert len(recorder.calls) == 1
