import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import baseline

pytestmark = pytest.mark.e2e

PASSING_PROBE = "def test_probe():\n    pass\n"
FAILING_PROBE = "def test_probe():\n    assert 1 == 2\n"
IMPORTING_PROBE = "import probe_pkg\n\n\ndef test_probe():\n    pass\n"


def _python(directory: Path, body: str = "") -> Path:
    python = directory / "python"
    python.write_text(f"#!/bin/sh\n{body}\nexec {sys.executable} \"$@\"\n", encoding="utf-8")
    python.chmod(0o755)
    return python


def _run(
    repository: Path,
    directory: Path,
    probe: str = PASSING_PROBE,
    body: str = "",
    timeout: float = baseline.TIMEOUT,
) -> subprocess.CompletedProcess[str] | None:
    (repository / "test_probe.py").write_text(probe, encoding="utf-8")
    return baseline._run_pytest(_python(directory, body), repository, directory / "report.xml", ["test_probe.py"], timeout)


def test_a_passing_probe_returns_the_child_result(repository: Path, tmp_path: Path):
    result = _run(repository, tmp_path)
    assert result is not None
    assert result.returncode == 0


def test_the_child_runs_in_the_folder_it_is_given(repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    result = _run(repository, tmp_path)
    assert result is not None
    assert "1 passed" in result.stdout


def test_the_child_output_is_captured(repository: Path, tmp_path: Path):
    result = _run(repository, tmp_path)
    assert result is not None
    assert "1 passed" in result.stdout


def test_output_bytes_that_are_not_utf8_are_replaced(repository: Path, tmp_path: Path):
    result = _run(repository, tmp_path, body=r"printf '\377'")
    assert result is not None
    assert "�" in result.stdout


def test_the_child_imports_the_source_folder_of_the_repository(repository: Path, tmp_path: Path):
    package = repository / "src" / "probe_pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    result = _run(repository, tmp_path, probe=IMPORTING_PROBE)
    assert result is not None
    assert "1 passed" in result.stdout


def test_a_child_that_outlives_the_timeout_gives_no_result(repository: Path, tmp_path: Path):
    assert _run(repository, tmp_path, body="sleep 3", timeout=0.2) is None


def test_a_failing_probe_returns_its_result_without_raising(repository: Path, tmp_path: Path):
    result = _run(repository, tmp_path, probe=FAILING_PROBE)
    assert result is not None
    assert result.returncode == 1
    assert "1 failed" in result.stdout
