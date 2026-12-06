import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from test_hooks import CLEAN, COMMENTED, hook, stop

from quality_gates import environment, hooks, lint, shell, suite, tools, trace

OTHER = "\n\ndef largest(values):\n    return max(values)\n"


def commit(root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    author = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "-C", str(root), *author, "commit", "-qm", "base"], check=True)


@pytest.mark.parametrize(
    ("call", "stdout", "expected"),
    [
        (lambda: suite._head_text(Path("/"), "a.py"), b"text", "text"),
        (lambda: trace._branch(Path("/")), "main\n", "main"),
        (lambda: shell._changed(Path("/")), "?? a.py\0", [Path("/") / "a.py"]),
    ],
)
def test_git_runs_with_the_event_environment(
    monkeypatch: pytest.MonkeyPatch, call: Callable[[], object], stdout: str | bytes, expected: object
) -> None:
    def fake(args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        if options.get("env") == {"K": "v"}:
            return subprocess.CompletedProcess(args, 0, stdout, "")
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(subprocess, "run", fake)
    with environment.use({"K": "v"}, "/"):
        assert call() == expected


def command(root: Path, mode: str, event: str = "PostToolUse") -> dict | None:
    payload = {
        "session_id": "s1",
        "cwd": str(root),
        "hook_event_name": event,
        "tool_name": "Bash",
        "tool_use_id": "t1",
        "tool_input": {"command": "python3 write.py"},
    }
    return hook(mode, payload)


def shell_write(root: Path, path: Path, text: str, event: str = "PostToolUse") -> dict | None:
    command(root, "pre-bash")
    path.write_text(text, encoding="utf-8")
    return command(root, "post-bash", event)


def test_a_shell_command_that_writes_a_comment_is_blocked(repository: Path):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    commit(repository)
    answer = shell_write(repository, path, COMMENTED)
    assert answer["decision"] == "block"
    assert "no-comments" in answer["reason"]


def test_work_already_in_the_tree_is_not_charged_to_the_session(repository: Path):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    commit(repository)
    path.write_text(COMMENTED, encoding="utf-8")
    assert shell_write(repository, path, COMMENTED + OTHER) is None
    assert stop() is None


def test_a_failed_command_reports_through_context(repository: Path):
    path = repository / "src" / "m.py"
    answer = shell_write(repository, path, COMMENTED, event="PostToolUseFailure")
    assert "no-comments" in answer["hookSpecificOutput"]["additionalContext"]


def test_the_stop_checks_the_files_a_shell_command_wrote(repository: Path):
    path = repository / "src" / "m.py"
    assert shell_write(repository, path, "import os\n\n\n" + CLEAN) is None
    answer = stop()
    assert answer["decision"] == "block"
    assert "F401" in answer["reason"]


def test_a_check_that_cannot_run_is_reported_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(tools, "_uvx", lambda: str(tmp_path / "missing-uvx"))
    monkeypatch.setattr(tools, "_PREFIXES", {})
    assert lint.findings(tmp_path / "m.py", CLEAN) == []
    first = hooks.with_notices(None, {"session_id": "s1"})
    assert "ruff" in first["systemMessage"]
    assert hooks.with_notices(None, {"session_id": "s1"}) is None
