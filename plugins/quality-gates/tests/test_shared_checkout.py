"""A session's first edit in a checkout that another active session is changing goes to a worktree of its own."""

import os
import subprocess
import time
from pathlib import Path

import pytest
from test_shell import commit

from quality_gates import hooks, shared_checkout, state

MINUTE = 60


@pytest.fixture(autouse=True)
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(shared_checkout.SWITCH, "on")


def _changed(session_id: str, path: Path) -> None:
    with state.session(session_id) as record:
        record.originals[str(path)] = ""


def _idle(session_id: str, seconds: int) -> None:
    then = time.time() - seconds
    os.utime(state.data_folder() / "sessions" / f"{session_id}.json", (then, then))


def _ask(path: Path, agent: str | None = None) -> dict | None:
    payload = {"session_id": "s1", "tool_input": {"file_path": str(path), "content": "VALUE = 1\n"}}
    return hooks.pre_edit(payload | ({"agent_id": agent} if agent else {}))


def _denial(answer: dict | None) -> str:
    assert answer is not None
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    return answer["hookSpecificOutput"]["permissionDecisionReason"]


def test_the_main_chat_is_sent_to_a_worktree_when_another_active_session_changes_the_checkout(repository: Path):
    _changed("other", repository / "src" / "a.py")
    reason = _denial(_ask(repository / "src" / "b.py"))
    assert "EnterWorktree" in reason
    assert str(repository) in reason


def test_a_subagent_is_told_to_hand_the_move_to_the_main_chat(repository: Path):
    _changed("other", repository / "src" / "a.py")
    reason = _denial(_ask(repository / "src" / "b.py", agent="a1"))
    assert "main chat" in reason
    assert str(repository) in reason


def test_a_session_idle_for_twenty_nine_minutes_still_holds_the_checkout(repository: Path):
    _changed("other", repository / "src" / "a.py")
    _idle("other", 29 * MINUTE)
    assert "EnterWorktree" in _denial(_ask(repository / "src" / "b.py"))


def test_a_session_idle_for_thirty_one_minutes_no_longer_holds_the_checkout(repository: Path):
    _changed("other", repository / "src" / "a.py")
    _idle("other", 31 * MINUTE)
    assert _ask(repository / "src" / "b.py") is None


def test_a_session_that_already_changed_the_checkout_keeps_working_in_it(repository: Path):
    _changed("s1", repository / "src" / "c.py")
    _changed("other", repository / "src" / "a.py")
    assert _ask(repository / "src" / "b.py") is None


def test_changes_in_another_repository_do_not_hold_this_checkout(repository: Path, tmp_path: Path):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(elsewhere)], check=True)
    _changed("other", elsewhere / "src" / "a.py")
    assert _ask(repository / "src" / "b.py") is None


def test_a_linked_worktree_of_the_same_repository_is_a_checkout_of_its_own(repository: Path, tmp_path: Path):
    (repository / "src" / "a.py").write_text("VALUE = 0\n", encoding="utf-8")
    commit(repository)
    linked = tmp_path / "linked"
    subprocess.run(["git", "-C", str(repository), "worktree", "add", "-q", str(linked)], check=True)
    _changed("other", repository / "src" / "a.py")
    assert _ask(linked / "src" / "b.py") is None


def test_a_session_moved_to_a_worktree_inside_the_repository_no_longer_holds_the_main_checkout(repository: Path):
    (repository / "src" / "a.py").write_text("VALUE = 0\n", encoding="utf-8")
    commit(repository)
    nested = repository / ".claude" / "worktrees" / "task"
    subprocess.run(["git", "-C", str(repository), "worktree", "add", "-q", str(nested)], check=True)
    _changed("other", nested / "src" / "a.py")
    assert _ask(repository / "src" / "b.py") is None


def test_a_file_outside_every_repository_is_never_held(tmp_path: Path):
    loose = tmp_path / "loose"
    loose.mkdir()
    _changed("other", loose / "a.py")
    assert _ask(loose / "b.py") is None


def test_an_unreadable_record_of_another_session_holds_nothing(repository: Path):
    folder = state.data_folder() / "sessions"
    folder.mkdir(parents=True)
    (folder / "other.json").write_bytes(b"\xff{not json")
    assert _ask(repository / "src" / "b.py") is None


def test_the_switch_off_lets_sessions_share_the_checkout(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(shared_checkout.SWITCH, "off")
    _changed("other", repository / "src" / "a.py")
    assert _ask(repository / "src" / "b.py") is None
