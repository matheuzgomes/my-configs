import subprocess
from pathlib import Path

import pytest

from quality_gates import hooks, trace
from quality_gates.violation import Violation

PR_COMMAND = "gh pr create --title t --body-file body.md"
BLOCK_LESS_BODY = "text without the block"
DENY_KEY = "hookSpecificOutput"
EXPECTED_REFUSAL = {
    DENY_KEY: {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": trace.REFUSAL
        + "## Quality gates\nStill open when the session ended:\n- src/a.py: no-comments — the note",
    }
}


def record_open_violation(repository: Path) -> None:
    module = repository / "src" / "a.py"
    module.write_text("x = 1\n", encoding="utf-8")
    trace.record(trace.PENDING, [(Violation(str(module), 1, "no-comments", "comment", "anchor"), "the note")])


@pytest.mark.parametrize(
    "shape",
    [
        pytest.param({}, id="no-tool-input"),
        pytest.param({"tool_input": {}}, id="no-command"),
    ],
)
def test_pre_bash_without_a_command_is_allowed(repository: Path, shape: dict) -> None:
    record_open_violation(repository)
    payload = {"session_id": "s2", "cwd": str(repository), "tool_use_id": "t1"} | shape
    assert hooks.pre_bash(payload) is None


@pytest.mark.parametrize(
    ("cwd_source", "process_folder"),
    [
        pytest.param("payload", "other", id="cwd-in-payload"),
        pytest.param("process", "repository", id="cwd-from-process"),
    ],
)
def test_pull_request_is_refused_in_the_repository_of_the_payload_cwd(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cwd_source: str, process_folder: str
) -> None:
    record_open_violation(repository)
    (repository / "body.md").write_text(BLOCK_LESS_BODY, encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    monkeypatch.chdir(repository if process_folder == "repository" else other)
    payload = {"session_id": "s2", "tool_use_id": "t1", "tool_input": {"command": PR_COMMAND}}
    if cwd_source == "payload":
        payload["cwd"] = str(repository)
    assert hooks.pre_bash(payload) == EXPECTED_REFUSAL


def test_pull_request_whose_body_file_holds_the_block_is_allowed_without_a_payload_cwd(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_open_violation(repository)
    (repository / "body.md").write_text("Quality gates: src/a.py: no-comments", encoding="utf-8")
    monkeypatch.chdir(repository)
    payload = {"session_id": "s2", "tool_use_id": "t1", "tool_input": {"command": PR_COMMAND}}
    assert hooks.pre_bash(payload) is None
