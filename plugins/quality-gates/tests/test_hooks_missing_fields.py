from pathlib import Path

import pytest

from quality_gates import state, trace
from tests.support import hook
from tests.test_hooks_tool_events import MODULE, SESSION, VIOLATING, shell_payload, write

PULL_URL = "https://github.com/owner/repo/pull/1"


def test_a_missing_cwd_leaves_the_session_as_an_empty_cwd_does(repository: Path) -> None:
    payload = shell_payload(repository)
    del payload["cwd"]
    hook("pre-bash", payload)
    write(repository, MODULE, VIOLATING)
    assert hook("post-bash", payload) is None
    with state.session(SESSION) as record:
        assert record.pending == {}
        assert record.watched == []
        assert record.preexisting == {}


def test_a_missing_command_in_tool_input_binds_nothing(repository: Path) -> None:
    payload = shell_payload(repository)
    payload["tool_input"] = {}
    assert hook("pre-bash", payload) is None
    assert hook("post-bash", payload) is None


def test_trace_takes_a_missing_command_as_no_command(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> Path:
        raise AssertionError("a missing command must not reach the repository lookup")

    monkeypatch.setattr(trace, "_repository", refuse)
    assert trace.guard(None, str(repository)) is None
    assert trace.published(None, str(repository), PULL_URL) is None
