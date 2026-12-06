import subprocess
from pathlib import Path

import pytest

from quality_gates import hooks, reports, trace
from tests.support import hook
from tests.test_hooks import CLEAN, edit, stop
from tests.test_hooks_tool_events import MODULE, VIOLATING

PULL_REQUEST_OUTPUT = "https://github.com/acme/app/pull/7\n"
USAGE_ERROR = "ERROR: usage: pytest [options] [file_or_dir]\npytest: error: unrecognized arguments: --cov --cov-report=json:out.json\n"


def _commit(repository: Path) -> None:
    subprocess.run(
        ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base"],
        check=True,
    )


def _create_payload(command: str, output: str, cwd: str | None) -> dict:
    payload: dict = {
        "session_id": "s2",
        "tool_use_id": "t2",
        "tool_input": {"command": command},
        "tool_response": {"stdout": output},
    }
    if cwd is not None:
        payload["cwd"] = cwd
    return payload


@pytest.mark.parametrize("sent_cwd", [True, False])
def test_pull_request_binds_the_owed_entries_of_the_repository_it_names(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, sent_cwd: bool
) -> None:
    _commit(repository)
    edit(repository / MODULE, CLEAN, VIOLATING)
    stop()
    stop(reply=f"{MODULE}: ARG001: kept on purpose")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere if sent_cwd else repository.parent)
    hooks.post_bash(_create_payload(f"cd {repository.name} && gh pr create --fill", PULL_REQUEST_OUTPUT, str(repository.parent) if sent_cwd else None))
    assert trace.block(repository) != ""
    subprocess.run(["git", "-C", str(repository), "checkout", "-q", "-b", "feature"], check=True)
    assert trace.block(repository) == ""


def test_unrecognized_coverage_option_marks_the_session_without_an_id(repository: Path) -> None:
    payload = _create_payload("pytest --cov", USAGE_ERROR, None)
    del payload["session_id"]
    hook("post-bash", payload)
    assert reports.coverage_off_path("").exists()


@pytest.mark.parametrize(
    ("output", "marked"),
    [
        ("__main__.py: error: unrecognized arguments: -q --cov --cov-branch\n", True),
        ('quality_gates/hooks.py:22:UNRECOGNIZED = "unrecognized arguments: --cov"\n', False),
        ('tests/test_x.py:112:    stderr = "pytest: error: unrecognized arguments: --cov"\n', False),
        ("pytest: error: unrecognized arguments: --verbose-extra\n", False),
    ],
)
def test_only_pytest_own_usage_error_about_cov_turns_coverage_off(repository: Path, output: str, *, marked: bool) -> None:
    payload = _create_payload("pytest -q", output, str(repository))
    hook("post-bash", payload)
    assert reports.coverage_off_path(payload["session_id"]).exists() is marked
