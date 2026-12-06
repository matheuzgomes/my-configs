import subprocess
from pathlib import Path

import pytest
from test_hooks import edit, hook, stop
from test_shell import commit, shell_write

from quality_gates import environment, hooks, main_edits, running, state
from quality_gates.state import Session


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(main_edits.SWITCH, "on")


def _text(rewritten: int, total: int = 60) -> str:
    return "".join(f"new{i} = {i}\n" if i < rewritten else f"old{i} = {i}\n" for i in range(total))


def _lines(prefix: str, count: int) -> str:
    return "".join(f"{prefix}{i} = {i}\n" for i in range(count))


def _overrun(repository: Path) -> Path:
    path = repository / "src" / "m.py"
    path.write_text(_text(0), encoding="utf-8")
    commit(repository)
    shell_write(repository, path, _lines("VALUE_", 30))
    return path


def test_a_new_source_file_of_twenty_lines_is_allowed_and_its_baseline_is_kept(repository: Path, on: None):
    record = Session()
    path = repository / "src" / "a.py"
    assert main_edits.review(record, path, state.MAIN, _lines("x", 20)) is None
    assert record.turn_texts == {str(path): ""}


def test_a_new_source_file_of_twenty_one_lines_is_denied_with_the_budget(repository: Path, on: None):
    record = Session()
    reason = main_edits.review(record, repository / "src" / "a.py", state.MAIN, _lines("x", 21))
    assert reason is not None
    assert "a.py" in reason
    assert "21" in reason
    assert "20" in reason


def test_the_budget_is_per_turn_against_the_text_before_the_first_edit(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_lines("base", 10), encoding="utf-8")
    record = Session()
    assert main_edits.review(record, path, state.MAIN, _lines("base", 10) + _lines("more", 15)) is None
    path.write_text(_lines("base", 10) + _lines("more", 15), encoding="utf-8")
    assert main_edits.review(record, path, state.MAIN, _lines("base", 10) + _lines("more", 21)) is not None


def test_the_same_lines_rewritten_again_in_the_turn_are_counted_once(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_text(0, 10), encoding="utf-8")
    record = Session()
    assert main_edits.review(record, path, state.MAIN, _text(10, 10)) is None
    path.write_text(_text(10, 10), encoding="utf-8")
    assert main_edits.review(record, path, state.MAIN, _text(10, 10).replace("new", "newer")) is None


def test_a_changed_file_on_disk_makes_a_second_source_file_a_reason_naming_both(repository: Path, on: None):
    record = Session()
    main_edits.review(record, repository / "src" / "a.py", state.MAIN, _lines("x", 5))
    (repository / "src" / "a.py").write_text(_lines("x", 5), encoding="utf-8")
    reason = main_edits.review(record, repository / "src" / "b.py", state.MAIN, _lines("y", 5))
    assert reason is not None
    assert "a.py" in reason
    assert "b.py" in reason


def test_an_unchanged_file_is_not_a_changed_file(repository: Path, on: None):
    record = Session()
    main_edits.review(record, repository / "src" / "a.py", state.MAIN, _lines("x", 5))
    assert main_edits.review(record, repository / "src" / "b.py", state.MAIN, _lines("y", 5)) is None


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("tests/test_a.py", id="test file"),
        pytest.param("src/conftest.py", id="conftest"),
        pytest.param("docs/notes.md", id="markdown file"),
        pytest.param(None, id="python file outside any repository"),
    ],
)
def test_a_file_that_does_not_count_is_allowed_and_not_kept(repository: Path, tmp_path: Path, on: None, name: str | None):
    record = Session()
    path = tmp_path / "loose.py" if name is None else repository / name
    assert main_edits.review(record, path, state.MAIN, _lines("x", 30)) is None
    assert record.turn_texts == {}


def test_a_subagent_is_never_denied_and_nothing_is_kept(repository: Path, on: None):
    record = Session()
    assert main_edits.review(record, repository / "src" / "a.py", "a1", _lines("x", 30)) is None
    assert record.turn_texts == {}


def test_with_the_switch_off_nothing_is_judged(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(main_edits.SWITCH, "off")
    path = repository / "src" / "a.py"
    path.write_text(_lines("x", 30), encoding="utf-8")
    record = Session()
    assert main_edits.review(record, path, state.MAIN, None) is None
    main_edits.before_shell(record, [str(path)], state.MAIN)
    assert main_edits.after_shell(record, [path], state.MAIN) is None
    assert main_edits.owed(record) is None
    assert record.turn_texts == {}


@pytest.mark.parametrize(
    ("event_environment", "expected"),
    [({}, True), ({"QUALITY_GATES_ORCHESTRATION": "on"}, True), ({"QUALITY_GATES_ORCHESTRATION": "off"}, False)],
    ids=["unset", "on", "off"],
)
def test_the_switch_is_on_unless_the_event_environment_turns_it_off(monkeypatch: pytest.MonkeyPatch, event_environment: dict[str, str], *, expected: bool) -> None:
    monkeypatch.delenv(main_edits.SWITCH, raising=False)
    with environment.use(event_environment, "/"):
        assert main_edits.enabled() is expected


def test_begin_turn_forgets_the_lines_of_the_turn_that_ended(repository: Path, on: None):
    path = repository / "src" / "a.py"
    record = Session()
    main_edits.review(record, path, state.MAIN, _lines("x", 20))
    path.write_text(_lines("x", 20), encoding="utf-8")
    main_edits.begin_turn(record)
    assert main_edits.review(record, repository / "src" / "b.py", state.MAIN, _lines("y", 20)) is None


def test_the_session_keeps_the_turn_texts_across_saves(plugin_data: Path):
    with state.session("s1") as record:
        record.turn_texts["/x/a.py"] = "old\n"
    with state.session("s1") as record:
        assert record.turn_texts == {"/x/a.py": "old\n"}


@pytest.mark.parametrize("lines", [pytest.param(20, id="twenty lines"), pytest.param(21, id="twenty one lines")])
def test_a_shell_rewrite_is_judged_by_the_lines_it_changed(repository: Path, on: None, lines: int):
    path = repository / "src" / "a.py"
    path.write_text(_text(0), encoding="utf-8")
    commit(repository)
    path.write_text(_text(lines), encoding="utf-8")
    reason = main_edits.after_shell(Session(), [path], state.MAIN)
    if lines > main_edits.MAX_LINES:
        assert "a.py" in reason
        assert reason.endswith(main_edits.UNDO)
    else:
        assert reason is None


def test_lines_the_tree_already_changed_before_the_command_are_not_charged(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_text(0), encoding="utf-8")
    commit(repository)
    path.write_text(_text(50), encoding="utf-8")
    record = Session()
    main_edits.before_shell(record, [str(path)], state.MAIN)
    path.write_text(_text(53), encoding="utf-8")
    assert main_edits.after_shell(record, [path], state.MAIN) is None


def test_a_subagent_change_is_never_charged_to_the_main_chat(repository: Path, on: None):
    path = repository / "src" / "a.py"
    record = Session()
    main_edits.review(record, path, state.MAIN, _lines("x", 3))
    path.write_text(_lines("x", 3) + _lines("y", 100), encoding="utf-8")
    main_edits.taken_over(record, [path], "a1")
    assert main_edits.owed(record) is None
    assert main_edits.review(record, repository / "src" / "b.py", state.MAIN, _lines("z", 5)) is None


def test_a_reason_goes_away_once_the_file_is_back_at_its_baseline(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_text(0), encoding="utf-8")
    commit(repository)
    path.write_text(_text(21), encoding="utf-8")
    assert main_edits.after_shell(Session(), [path], state.MAIN) is not None
    path.write_text(_text(0), encoding="utf-8")
    record = Session()
    main_edits.after_shell(record, [path], state.MAIN)
    assert main_edits.owed(record) is None


def test_taken_over_by_the_main_chat_leaves_the_turn_texts_unchanged(repository: Path, on: None):
    path = repository / "src" / "a.py"
    record = Session()
    main_edits.review(record, path, state.MAIN, _lines("x", 3))
    before = dict(record.turn_texts)
    main_edits.taken_over(record, [path], state.MAIN)
    assert record.turn_texts == before


def test_the_pre_edit_hook_denies_a_content_of_twenty_one_lines_and_a_prompt_starts_over(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(main_edits.SWITCH, "on")
    first, second = repository / "src" / "a.py", repository / "src" / "b.py"

    def ask(path: Path, content: str, agent: str | None = None) -> dict | None:
        payload = {"session_id": "s1", "tool_input": {"file_path": str(path), "content": content}}
        return hooks.pre_edit(payload | ({"agent_id": agent} if agent else {}))

    denied = ask(first, _lines("x", 21))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "a.py" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert ask(first, _lines("x", 21), agent="a1") is None
    assert ask(first, _lines("x", 3)) is None
    first.write_text(_lines("x", 3), encoding="utf-8")
    hooks.user_prompt({"session_id": "s1"})
    assert ask(second, _lines("y", 3)) is None


@pytest.mark.parametrize("event", ["PostToolUse", "PostToolUseFailure"])
def test_a_shell_command_of_the_main_chat_that_overruns_the_budget_is_answered_with_undo(repository: Path, monkeypatch: pytest.MonkeyPatch, event: str):
    monkeypatch.setenv(main_edits.SWITCH, "on")
    path = repository / "src" / "m.py"
    path.write_text(_text(0), encoding="utf-8")
    commit(repository)
    answer = shell_write(repository, path, _lines("VALUE_", 30), event)
    reason = answer["reason"] if event == "PostToolUse" else answer["hookSpecificOutput"]["additionalContext"]
    assert main_edits.UNDO in reason
    if event == "PostToolUse":
        assert answer["decision"] == "block"


def test_stop_blocks_the_main_chat_over_the_budget_and_not_when_a_stop_hook_is_active(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(main_edits.SWITCH, "on")
    _overrun(repository)
    assert main_edits.UNDO in stop()["reason"]
    answer = hook("stop", {"session_id": "s1", "transcript_path": "", "last_assistant_message": "", "stop_hook_active": True})
    assert main_edits.UNDO not in str(answer or "")


def test_stop_is_not_blocked_by_an_edit_a_subagent_made_after_the_main_chat(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(main_edits.SWITCH, "on")
    path = repository / "src" / "a.py"
    before = _lines("x", 3)
    hooks.pre_edit({"session_id": "s1", "tool_input": {"file_path": str(path), "content": before}})
    path.write_text(before, encoding="utf-8")
    edit(path, before, before + _lines("y", 100), agent="a1")
    assert main_edits.UNDO not in str(stop() or "")


@pytest.mark.parametrize(
    ("committed", "kept"),
    [
        pytest.param(25, None, id="test_a_committed_file_the_shell_deleted_is_not_a_changed_file"),
        pytest.param(30, 20, id="test_a_shell_that_only_removed_lines_from_a_committed_file_is_not_charged"),
    ],
)
def test_a_committed_file_the_shell_shrank_or_deleted_is_not_charged(repository: Path, on: None, committed: int, kept: int | None):
    path = repository / "src" / "a.py"
    path.write_text(_lines("x", committed), encoding="utf-8")
    commit(repository)
    if kept is None:
        path.unlink()
    else:
        path.write_text(_lines("x", kept), encoding="utf-8")
    record = Session()
    assert main_edits.after_shell(record, [path], state.MAIN) is None
    assert main_edits.review(record, repository / "src" / "b.py", state.MAIN, _lines("y", 5)) is None
    assert main_edits.owed(record) is None


@pytest.mark.parametrize(
    ("extra", "charged"),
    [
        pytest.param(0, False, id="test_a_file_moved_by_the_shell_with_the_same_text_is_not_charged"),
        pytest.param(21, True, id="test_a_file_moved_by_the_shell_with_twenty_one_new_lines_is_charged_by_its_new_lines"),
    ],
)
def test_a_file_moved_by_the_shell_is_charged_by_its_new_lines(repository: Path, on: None, extra: int, *, charged: bool):
    old, new = repository / "src" / "old.py", repository / "src" / "new.py"
    old.write_text(_lines("x", 25), encoding="utf-8")
    commit(repository)
    old.unlink()
    new.write_text(_lines("x", 25) + _lines("y", extra), encoding="utf-8")
    reason = main_edits.after_shell(Session(), [new], state.MAIN)
    if charged:
        assert reason is not None
        assert "new.py" in reason
    else:
        assert reason is None


def test_a_shell_while_a_subagent_works_takes_the_disk_text_as_the_baseline(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_lines("x", 5), encoding="utf-8")
    commit(repository)
    record = Session()
    running.seen(record, "a1")
    path.write_text(_lines("x", 5) + _lines("y", 30), encoding="utf-8")
    assert main_edits.after_shell(record, [path], state.MAIN) is None
    assert record.turn_texts[str(path)] == path.read_text(encoding="utf-8")


def test_a_shell_with_no_subagent_working_charges_the_thirty_new_lines(repository: Path, on: None):
    path = repository / "src" / "a.py"
    path.write_text(_lines("x", 5), encoding="utf-8")
    commit(repository)
    path.write_text(_lines("x", 5) + _lines("y", 30), encoding="utf-8")
    reason = main_edits.after_shell(Session(), [path], state.MAIN)
    assert reason is not None
    assert "a.py" in reason


def test_the_reason_names_the_file_already_changed_before_the_file_under_review(repository: Path, on: None):
    a, b = repository / "src" / "a.py", repository / "src" / "b.py"
    b.write_text(_lines("x", 5), encoding="utf-8")
    record = Session()
    main_edits.before_shell(record, [str(b)], state.MAIN)
    assert main_edits.review(record, a, state.MAIN, _lines("x", 3)) is None
    a.write_text(_lines("x", 3), encoding="utf-8")
    reason = main_edits.review(record, b, state.MAIN, _lines("z", 5))
    assert reason is not None
    assert reason.index("a.py") < reason.index("b.py")


def test_a_repository_without_commits_charges_a_new_source_file_of_twenty_one_lines(tmp_path: Path, on: None):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    path = tmp_path / "src" / "new.py"
    path.parent.mkdir()
    path.write_text(_lines("x", 21), encoding="utf-8")
    reason = main_edits.after_shell(Session(), [path], state.MAIN)
    assert reason is not None
    assert "new.py" in reason
