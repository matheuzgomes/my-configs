import subprocess
from pathlib import Path

import pytest

from quality_gates import hooks, reports, trace
from tests.inprocess import run_pytest
from tests.support import hook
from tests.test_hooks import CLEAN, edit, stop, stop_payload
from tests.test_hooks_post_bash_trace import PULL_REQUEST_OUTPUT, _commit, _create_payload
from tests.test_hooks_tool_events import MODULE, STOP_BLOCK, STOP_TAIL, VIOLATING, shell_payload, write


def _command(repository: Path, *, with_id: bool) -> dict:
    payload = shell_payload(repository)
    if not with_id:
        del payload["tool_use_id"]
    return payload


@pytest.mark.parametrize("with_id", [True, False])
def test_a_command_that_changes_nothing_is_not_charged_an_earlier_change(repository: Path, *, with_id: bool) -> None:
    edit(repository / MODULE, CLEAN, VIOLATING)
    hook("pre-bash", _command(repository, with_id=with_id))
    assert hook("post-bash", _command(repository, with_id=with_id)) is None


TEST_FILE = "tests/test_mod.py"


@pytest.mark.parametrize("agent", [None, "sub-1"])
def test_a_shell_change_owes_a_test_run_to_the_agent_that_made_it(repository: Path, agent: str | None) -> None:
    hook("pre-bash", shell_payload(repository, agent=agent))
    write(repository, MODULE, CLEAN)
    write(repository, TEST_FILE, "def test_total():\n    assert total([1]) == 1\n")
    assert hook("post-bash", shell_payload(repository, agent=agent)) is None
    assert hook("stop", stop_payload(agent)) == {
        "decision": "block",
        "reason": (
            f"{STOP_BLOCK}{repository}:1: tests-green: no test run passed after the last Python change: run the "
            f"tests that cover it and let the summary show\n"
            f"{repository / TEST_FILE}:2: F821: Undefined name `total`{STOP_TAIL}"
        ),
    }


PASSING = "def test_total():\n    assert 1 + 1 == 2\n"


def _pytest_run(repository: Path) -> None:
    report = reports.path_for("s1")
    report.parent.mkdir(parents=True, exist_ok=True)
    run_pytest(["-q", f"--junitxml={report}"], repository)


def test_a_later_change_in_another_repository_does_not_reopen_a_settled_one(repository: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    hook("pre-bash", shell_payload(repository))
    write(repository, MODULE, CLEAN)
    write(repository, TEST_FILE, PASSING)
    hook("post-bash", shell_payload(repository))
    command = shell_payload(repository)
    command["tool_input"]["command"] = "pytest -q"
    hook("pre-bash", command)
    _pytest_run(repository)
    hook("post-bash", command)
    hook("pre-bash", shell_payload(other, agent="sub-1"))
    write(other, MODULE, CLEAN)
    hook("post-bash", shell_payload(other, agent="sub-1"))
    assert hook("stop", stop_payload()) is None


@pytest.mark.parametrize(("sent", "session"), [("repository", "s2"), ("elsewhere", "s1")])
def test_pull_request_binds_the_owed_repository_named_by_cwd_or_known_to_the_session(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: str, session: str
) -> None:
    _commit(repository)
    edit(repository / MODULE, CLEAN, VIOLATING)
    stop()
    stop(reply=f"{MODULE}: ARG001: kept on purpose")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    payload = _create_payload("gh pr create --fill", PULL_REQUEST_OUTPUT, str(repository if sent == "repository" else elsewhere))
    payload["session_id"] = session
    hooks.post_bash(payload)
    assert trace.block(repository) != ""
    subprocess.run(["git", "-C", str(repository), "checkout", "-q", "-b", "feature"], check=True)
    assert trace.block(repository) == ""


def test_a_shell_command_without_a_cwd_charges_no_repository_it_does_not_know(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(repository)
    payload = shell_payload(repository)
    del payload["cwd"]
    hook("pre-bash", payload)
    write(repository, MODULE, VIOLATING)
    assert hook("post-bash", payload) is None
