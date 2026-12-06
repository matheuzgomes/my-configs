import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import baseline, tools

PYTHON = Path("/venv/bin/python")
COMMAND_HEAD = ["-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", "--maxfail=0"]
REAL_RUN_PYTEST = baseline._run_pytest
Recorded = list[tuple[object, dict[str, object]]]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Recorded:
    recorded: Recorded = []

    def run(command: object, **keywords: object) -> subprocess.CompletedProcess[str]:
        recorded.append((command, keywords))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(baseline, "_run_pytest", REAL_RUN_PYTEST)
    monkeypatch.setattr(baseline.subprocess, "run", run)
    return recorded


def test_run_pytest_runs_pytest_with_the_arguments_and_the_report_option(repository: Path, tmp_path: Path, calls: Recorded):
    report = tmp_path / "report.xml"
    result = baseline._run_pytest(PYTHON, repository, report, ["tests/test_calc.py::test_add", "-k", "add"])
    assert result is not None
    assert result.returncode == 0
    assert [command for command, _ in calls] == [["/venv/bin/python", "-m", "pytest", *COMMAND_HEAD, f"--junitxml={report}", "tests/test_calc.py::test_add", "-k", "add"]]


def test_run_pytest_without_arguments_ends_with_the_report_option(repository: Path, tmp_path: Path, calls: Recorded):
    report = tmp_path / "report.xml"
    baseline._run_pytest(PYTHON, repository, report, [])
    assert [command for command, _ in calls] == [["/venv/bin/python", "-m", "pytest", *COMMAND_HEAD, f"--junitxml={report}"]]


def test_run_pytest_passes_the_given_timeout_when_no_deadline_is_set(repository: Path, tmp_path: Path, calls: Recorded):
    baseline._run_pytest(PYTHON, repository, tmp_path / "report.xml", [], timeout=7)
    assert [keywords["timeout"] for _, keywords in calls] == [7]


def test_run_pytest_passes_the_given_timeout_when_the_deadline_is_far_away(repository: Path, tmp_path: Path, calls: Recorded):
    tools.deadline(1000)
    baseline._run_pytest(PYTHON, repository, tmp_path / "report.xml", [], timeout=7)
    assert [keywords["timeout"] for _, keywords in calls] == [7]


def test_run_pytest_caps_the_timeout_at_the_time_left_before_the_deadline(repository: Path, tmp_path: Path, calls: Recorded):
    tools.deadline(50)
    baseline._run_pytest(PYTHON, repository, tmp_path / "report.xml", [])
    [(_, keywords)] = calls
    assert 40 < keywords["timeout"] <= 50


def test_run_pytest_does_not_start_when_the_deadline_has_passed(repository: Path, tmp_path: Path, calls: Recorded):
    tools.deadline(-1)
    result = baseline._run_pytest(PYTHON, repository, tmp_path / "report.xml", [])
    assert result is None
    assert calls == []


def _real_run(tmp_path: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str] | None:
    folder = tmp_path / "folder"
    folder.mkdir()
    for name, text in files.items():
        (folder / name).write_bytes(text.encode())
    return REAL_RUN_PYTEST(Path(sys.executable), folder, tmp_path / "report.xml", ["-p", "no:randomly", "test_case.py"])


def test_run_pytest_reads_relative_files_from_the_folder(tmp_path: Path):
    result = _real_run(tmp_path, {"data.txt": "x", "test_case.py": "def test_reads():\n    assert open('data.txt').read() == 'x'\n"})
    assert result is not None
    assert result.returncode == 0


def test_run_pytest_captures_printed_output_as_text(tmp_path: Path):
    result = _real_run(tmp_path, {"test_case.py": "def test_prints():\n    print('marker-text')\n    assert False\n"})
    assert result is not None
    assert "marker-text" in result.stdout


def test_run_pytest_replaces_undecodable_output_bytes(tmp_path: Path):
    result = _real_run(tmp_path, {"test_case.py": "import atexit\nimport os\n\natexit.register(os.write, 1, b'\\xff')\n\ndef test_bytes():\n    assert True\n"})
    assert result is not None
    assert "\ufffd" in result.stdout


def test_run_pytest_sees_the_folder_environment(tmp_path: Path):
    expected = repr(str(tmp_path / "folder"))
    result = _real_run(tmp_path, {"test_case.py": f"import os\n\ndef test_env():\n    assert os.environ['PYTHONPATH'] == {expected}\n"})
    assert result is not None
    assert result.returncode == 0
