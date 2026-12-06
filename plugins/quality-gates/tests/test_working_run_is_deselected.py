import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

import pytest

from quality_gates import baseline, tools, working_run

Calls = list[tuple[tuple[Any, ...], dict[str, Any]]]


def _answering(stdout: str) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, stdout, "")

    return run


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    recorded: Calls = []
    answer = _answering("")

    def run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        recorded.append((args, kwargs))
        return answer(*args, **kwargs)

    monkeypatch.setattr(working_run.subprocess, "run", run)
    return recorded


def test_the_collect_run_on_the_exact_command_and_options_finds_the_file_deselected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "tests/test_calc.py"]
    options = {
        "cwd": tmp_path,
        "capture_output": True,
        "errors": "replace",
        "env": baseline.environment(tmp_path),
        "timeout": tools.limit(working_run.COLLECT_TIMEOUT),
    }

    def pytest_collect(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        matches = argv == command and kwargs == options
        stdout = "1 deselected in 0.01s\n" if matches else "collected 1 items\n"
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    monkeypatch.setattr(working_run.subprocess, "run", pytest_collect)
    assert working_run._is_deselected(Path(sys.executable), tmp_path, "tests/test_calc.py") is True


def test_no_time_left_means_no_run_and_not_deselected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, calls: Calls
) -> None:
    def no_time_left(timeout: float) -> None:
        return None

    monkeypatch.setattr(working_run.tools, "limit", no_time_left)
    assert working_run._is_deselected(Path(sys.executable), tmp_path, "tests/test_calc.py") is False
    assert calls == []


@pytest.mark.parametrize("error", [OSError("cannot start"), subprocess.TimeoutExpired("pytest", 1)])
def test_a_run_that_cannot_start_or_times_out_is_not_deselected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    def fail(*args: Any, **kwargs: Any) -> NoReturn:
        raise error

    monkeypatch.setattr(working_run.subprocess, "run", fail)
    assert working_run._is_deselected(Path(sys.executable), tmp_path, "tests/test_calc.py") is False


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        ("1 deselected in 0.01s\n", True),
        ("3 selected, 2 deselected\n", True),
        ("0 deselected in 0.01s\n", False),
        ("collected 3 items\n", False),
    ],
)
def test_only_a_positive_deselected_count_counts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stdout: str, *, expected: bool
) -> None:
    monkeypatch.setattr(working_run.subprocess, "run", _answering(stdout))
    assert working_run._is_deselected(Path(sys.executable), tmp_path, "tests/test_calc.py") is expected
