"""The guard hooks are registered for their tools and answer through the hook process."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS: Path = Path(__file__).resolve().parent.parent / "hooks"


@pytest.mark.parametrize(
    ("script", "matcher", "timeout"),
    [
        pytest.param("guard-bash.py", "Bash", 30, id="bash"),
        pytest.param("guard-files.py", "Read|Edit|Write|MultiEdit|NotebookEdit|Grep|Glob", 10, id="files"),
        pytest.param("unit-before-edit.py", "Edit|Write|MultiEdit", 10, id="units"),
    ],
)
def test_guard_is_registered(script: str, matcher: str, timeout: int) -> None:
    config: dict[str, object] = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
    found = [
        hook["timeout"]
        for entry in config["hooks"]["PreToolUse"]
        if entry["matcher"] == matcher
        for hook in entry["hooks"]
        if script in hook["command"]
    ]
    assert found == [timeout]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"tool_name": "Read", "tool_input": {"file_path": ".env"}}, "deny", id="read-env"),
        pytest.param(
            {"tool_name": "Read", "tool_input": {"file_path": "/tmp/claude-eval-x/home/cwd/.env"}}, "deny", id="read-env-under-tmp"
        ),
        pytest.param({"tool_name": "Read", "tool_input": {"file_path": ".env.example"}}, None, id="read-template"),
        pytest.param({"tool_name": "Glob", "tool_input": {"pattern": "**/.env"}}, None, id="glob-names-only"),
    ],
)
def test_files_hook_process(payload: dict[str, object], expected: str | None) -> None:
    result = subprocess.run(
        [sys.executable, str(HOOKS / "guard-files.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    decision = json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] if result.stdout else None
    assert decision == expected
