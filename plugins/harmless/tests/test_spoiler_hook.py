"""The spoiler hook asks for the harmless:spoiler skill before a pull request is created or edited."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = ["python3", str(PLUGIN / "hooks" / "spoiler-before-pr.py")]
HOOKS_JSON = PLUGIN / "hooks" / "hooks.json"
ALLOW = "allow"
DENY = "deny"
REASON = (
    "Blocked: invoke the harmless:spoiler skill before gh pr create or gh pr edit; "
    "it writes the title and body the reviewer reads."
)
CREATE = "gh pr create --fill"
EDIT = "gh pr edit 7 --body-file b.md"
NO_SKILL = {"type": "user", "message": {"content": "hi"}}


def run(payload: dict[str, Any]) -> str:
    """The hook's stdout for the payload."""
    done = subprocess.run(HOOK, input=json.dumps(payload), capture_output=True, text=True, check=True)
    return done.stdout


def decision(payload: dict[str, Any]) -> str:
    """The hook's permission decision for the payload: `allow` when it prints nothing."""
    stdout = run(payload)
    return json.loads(stdout)["hookSpecificOutput"]["permissionDecision"] if stdout else ALLOW


def transcript(path: Path, lines: list[dict[str, Any]]) -> Path:
    """Write the lines as a JSONL transcript at path."""
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def skill_call(skill: str) -> dict[str, Any]:
    """An assistant transcript line that invokes the Skill tool for `skill`."""
    block = {"type": "tool_use", "name": "Skill", "input": {"skill": skill}}
    return {"type": "assistant", "message": {"content": [block]}}


def bash(command: str, path: Path) -> dict[str, Any]:
    """A PreToolUse payload of a Bash call running `command` in a session transcript at path."""
    return {"tool_name": "Bash", "tool_input": {"command": command}, "transcript_path": str(path)}


@pytest.mark.parametrize(
    ("tool", "tool_input", "expected"),
    [
        pytest.param("Bash", {"command": CREATE}, DENY, id="create"),
        pytest.param("Bash", {"command": EDIT}, DENY, id="edit"),
        pytest.param("Bash", {"command": "gh pr view 7"}, ALLOW, id="view"),
        pytest.param("Bash", {"command": "git status"}, ALLOW, id="git-status"),
        pytest.param("Bash", {"command": 'git commit -m "run gh pr create later"'}, ALLOW, id="quoted-in-commit"),
        pytest.param("Bash", {"command": "echo gh pr edit"}, ALLOW, id="echoed"),
        pytest.param("Bash", {"command": f"cd repo && {CREATE}"}, DENY, id="after-and"),
        pytest.param("Bash", {"command": f"({EDIT})"}, DENY, id="subshell"),
        pytest.param("Bash", {"command": "git add .\ngh pr create --fill"}, DENY, id="newline"),
        pytest.param("Bash", {"command": "env X=1 gh pr create"}, DENY, id="env-assignment"),
        pytest.param("Bash", {"command": "FOO=1 gh pr create"}, DENY, id="variable-prefix"),
        pytest.param("Bash", {"command": "sudo gh pr create"}, DENY, id="sudo"),
        pytest.param("Bash", {"command": "time gh pr create"}, DENY, id="time"),
        pytest.param("Bash", {"command": "{ gh pr create; }"}, DENY, id="brace-group"),
        pytest.param("Bash", {"command": "if true; then gh pr create; fi"}, DENY, id="then-keyword"),
        pytest.param("Bash", {"command": "gh -R org/repo pr create"}, DENY, id="repo-flag"),
        pytest.param("Bash", {"command": "gh --repo=org/repo pr edit 7"}, DENY, id="repo-equals"),
        pytest.param("Edit", {"command": CREATE}, ALLOW, id="not-bash"),
    ],
)
def test_a_pull_request_write_without_the_skill_is_denied(tmp_path: Path, tool: str, tool_input: dict[str, str], expected: str) -> None:
    path = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert decision({"tool_name": tool, "tool_input": tool_input, "transcript_path": str(path)}) == expected


def test_the_refusal_gives_the_reason(tmp_path: Path) -> None:
    path = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    reason: str = json.loads(run(bash(CREATE, path)))["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == REASON


@pytest.mark.parametrize(
    ("skill", "expected"),
    [
        pytest.param("harmless:spoiler", ALLOW, id="plugin-name"),
        pytest.param("spoiler", ALLOW, id="short-name"),
        pytest.param("harmless:leash", DENY, id="other-skill"),
    ],
)
def test_the_spoiler_skill_must_be_invoked_in_the_session(tmp_path: Path, skill: str, expected: str) -> None:
    path = transcript(tmp_path / "session.jsonl", [NO_SKILL, skill_call(skill)])
    assert decision(bash(CREATE, path)) == expected


def test_lines_that_are_not_json_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text("not json\n" + json.dumps(skill_call("spoiler")) + "\n", encoding="utf-8")
    assert decision(bash(CREATE, path)) == ALLOW


def test_a_missing_transcript_allows_the_command(tmp_path: Path) -> None:
    assert decision(bash(CREATE, tmp_path / "missing.jsonl")) == ALLOW


@pytest.mark.parametrize(
    ("agent_lines", "session_lines", "expected"),
    [
        pytest.param([NO_SKILL], [skill_call("harmless:spoiler")], ALLOW, id="skill-in-session"),
        pytest.param([skill_call("harmless:spoiler")], [NO_SKILL], ALLOW, id="skill-in-agent"),
        pytest.param(None, [NO_SKILL], DENY, id="agent-missing"),
    ],
)
def test_the_skill_in_either_transcript_counts(tmp_path: Path, agent_lines: list[dict[str, Any]] | None, session_lines: list[dict[str, Any]], expected: str) -> None:
    session = transcript(tmp_path / "session.jsonl", session_lines)
    payload = bash(CREATE, session)
    if agent_lines is not None:
        payload["agent_transcript_path"] = str(transcript(tmp_path / "agent.jsonl", agent_lines))
    else:
        payload["agent_transcript_path"] = str(tmp_path / "missing.jsonl")
    assert decision(payload) == expected


def test_the_hook_is_registered_before_bash_tools() -> None:
    config: dict[str, Any] = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    entries = [entry for entry in config["hooks"]["PreToolUse"] if entry["matcher"] == "Bash"]
    commands = [hook["command"] for entry in entries for hook in entry["hooks"]]
    assert any("spoiler-before-pr.py" in command for command in commands)
