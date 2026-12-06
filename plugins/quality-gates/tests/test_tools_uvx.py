import subprocess
import time
from pathlib import Path

import pytest

from quality_gates import tools


class _Probe:
    def __init__(self, stdout: str, returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode
        self.calls: list[dict[str, object]] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(kwargs)
        return subprocess.CompletedProcess(command, self.returncode, self.stdout, "")


@pytest.fixture
def fresh_prefixes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_PREFIXES", {})


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)


def test_uvx_falls_back_to_the_local_bin_when_it_is_not_on_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert tools._uvx() == str(tmp_path / ".local" / "bin" / "uvx")


@pytest.mark.usefixtures("frozen_clock")
def test_limit_gives_the_time_left_when_exactly_the_minimum_is_left() -> None:
    tools.deadline(tools.MIN_SECONDS)
    assert tools.limit(30) == tools.MIN_SECONDS


@pytest.mark.usefixtures("frozen_clock")
def test_limit_caps_the_timeout_at_the_time_left() -> None:
    tools.deadline(30)
    assert tools.limit(60) == 30


def test_parse_takes_the_executable_after_from() -> None:
    assert tools._parse(["--from", "pkg==1", "tool", "a"]) == ("pkg==1", "tool", ["a"])


def test_prefix_probe_gets_the_process_environment(monkeypatch: pytest.MonkeyPatch, fresh_prefixes: None, tmp_path: Path) -> None:
    probe = _Probe(str(tmp_path))
    monkeypatch.setattr(tools.subprocess, "run", probe)
    monkeypatch.setenv("QG_PROBE", "yes")
    tools._prefix("pin")
    assert probe.calls[0]["env"]["QG_PROBE"] == "yes"


@pytest.mark.parametrize(("deadline_seconds", "expected"), [(None, 60), (30, 30)])
@pytest.mark.usefixtures("frozen_clock")
def test_prefix_probe_timeout_is_the_default_capped_at_the_deadline(
    monkeypatch: pytest.MonkeyPatch, fresh_prefixes: None, tmp_path: Path, deadline_seconds: float | None, expected: float
) -> None:
    probe = _Probe(str(tmp_path))
    monkeypatch.setattr(tools.subprocess, "run", probe)
    tools.deadline(deadline_seconds)
    tools._prefix("pin")
    assert probe.calls[0]["timeout"] == expected


def test_prefix_is_the_path_the_probe_printed(monkeypatch: pytest.MonkeyPatch, fresh_prefixes: None, tmp_path: Path) -> None:
    monkeypatch.setattr(tools.subprocess, "run", _Probe(f"{tmp_path}\n"))
    assert tools._prefix("pin") == tmp_path


def test_prefix_is_remembered_for_the_pin(monkeypatch: pytest.MonkeyPatch, fresh_prefixes: None, tmp_path: Path) -> None:
    probe = _Probe(str(tmp_path))
    monkeypatch.setattr(tools.subprocess, "run", probe)
    tools._prefix("pin")
    probe.stdout = ""
    assert tools._prefix("pin") == tmp_path
    assert len(probe.calls) == 1


@pytest.mark.parametrize(("printed", "returncode"), [("", 0), ("missing", 0), ("existing", 1)])
def test_prefix_is_none_when_the_probe_fails_or_prints_no_existing_path(
    monkeypatch: pytest.MonkeyPatch, fresh_prefixes: None, tmp_path: Path, printed: str, returncode: int
) -> None:
    paths = {"": "", "missing": str(tmp_path / "missing"), "existing": str(tmp_path)}
    monkeypatch.setattr(tools.subprocess, "run", _Probe(paths[printed], returncode))
    assert tools._prefix("pin") is None
