import json
from pathlib import Path

import pytest

from quality_gates import hooks, trace
from tests.support import hook

MODULE = "src/module.py"
CONTENT = "x = 1\n"
COMMAND = "pytest -q"
ENTRY = {
    "file": MODULE,
    "rule": "unused-import",
    "anchor": "os",
    "note": "left open",
    "kind": "pending",
    "branch": "",
}


@pytest.fixture(autouse=True)
def orchestration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_ORCHESTRATION", "on")


def _record(plugin_data: Path) -> dict:
    return json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))


def _shell_payload(repository: Path, tool_use_id: str | None, agent: str | None) -> dict:
    payload: dict = {"session_id": "s1", "cwd": str(repository), "tool_input": {"command": COMMAND}}
    if tool_use_id is not None:
        payload["tool_use_id"] = tool_use_id
    if agent is not None:
        payload["agent_id"] = agent
    return payload


@pytest.mark.parametrize(
    ("tool_use_id", "key", "agent"),
    [
        ("t1", "t1", None),
        (None, "", None),
        ("t1", "t1", "sub-1"),
    ],
)
def test_shell_command_notes_the_source_it_may_change(
    repository: Path, plugin_data: Path, tool_use_id: str | None, key: str, agent: str | None
) -> None:
    path = repository / MODULE
    path.write_text(CONTENT, encoding="utf-8")
    assert hook("pre-bash", _shell_payload(repository, tool_use_id, agent)) is None
    record = _record(plugin_data)
    assert set(record["pending"]) == {key}
    assert set(record["pending"][key]) == {str(path)}
    assert record["turn_texts"] == ({} if agent else {str(path): CONTENT})


def test_pull_request_is_refused_from_the_repositorys_own_folder(repository: Path, plugin_data: Path) -> None:
    target = trace._trace_file(repository)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps([ENTRY]), encoding="utf-8")
    payload = {
        "session_id": "s1",
        "cwd": str(repository),
        "tool_input": {"command": "gh pr create --title t"},
    }
    answer = hooks.pre_bash(payload)
    assert answer is not None
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason: str = answer["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith(trace.REFUSAL)
    assert MODULE in reason


def test_shell_event_without_a_cwd_records_no_changed_file(
    repository: Path, plugin_data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repository / MODULE).write_text(CONTENT, encoding="utf-8")
    monkeypatch.chdir(repository)
    hooks.pre_bash({"session_id": "s1", "tool_use_id": "t1", "tool_input": {"command": COMMAND}})
    assert _record(plugin_data)["pending"] == {"t1": {}}


def test_shell_event_without_a_command_is_allowed(repository: Path) -> None:
    payload = {"session_id": "s1", "cwd": str(repository), "tool_input": {}}
    assert hook("pre-bash", payload) is None
