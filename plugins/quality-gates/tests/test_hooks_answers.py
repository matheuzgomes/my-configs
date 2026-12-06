import json
from pathlib import Path

import pytest

from quality_gates import hooks, state
from quality_gates.stop_policy import Decision, Verdict
from quality_gates.violation import Violation

SOFT = Violation(path="src/a.py", line=3, rule="style", message="long line", anchor="anchor-soft")
HARD = Violation(path="src/a.py", line=5, rule="test-failure", message="tests fail", anchor="anchor-hard")
RUN = hooks._Run("s1", "main")


def test_a_stop_with_nothing_to_say_has_no_answer() -> None:
    answer = hooks._answer(Decision(Verdict.OPEN, {}), hooks._Found([], [], []), {}, "LOG")
    assert answer is None


def test_a_released_and_an_open_violation_are_listed_on_separate_lines() -> None:
    decision = Decision(Verdict.RELEASE, {}, released=(SOFT.key,), left_open=("open",))
    answer = hooks._answer(decision, hooks._Found([], [SOFT], []), {SOFT.key: "because"}, "LOG")
    assert answer == {
        "systemMessage": "quality-gates let 1 violation(s) through after 1 blocks without progress; logged in LOG; the pull request must show them\nquality-gates left 1 violation(s) open after 3 blocks without progress; the pull request must show them"
    }


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (hooks.FAILURE_EVENT, {"hookSpecificOutput": {"hookEventName": hooks.FAILURE_EVENT, "additionalContext": "why"}}),
        ("PostToolUse", {"decision": "block", "reason": "why"}),
    ],
)
def test_a_shell_reason_is_context_after_a_failure_and_a_block_otherwise(event: str, expected: dict) -> None:
    assert hooks._answer_to({"hook_event_name": event}, "why") == expected


def test_a_permission_answer_names_the_pre_tool_use_event_and_the_decision() -> None:
    assert hooks._permission("deny", "why") == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "why",
        }
    }


def test_a_shell_change_reports_the_over_budget_message_then_its_violations() -> None:
    answer = hooks._shell_answer({"hook_event_name": "PostToolUse"}, "over budget", [SOFT])
    assert answer == {
        "decision": "block",
        "reason": "over budget\nquality-gates: a shell command changed Python; fix these now.\nsrc/a.py:3: style: long line",
    }


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"tool_response": {"stdout": "out"}}, "out"),
        ({"tool_response": {}}, ""),
        ({"tool_response": {"stdout": None}}, ""),
        ({"tool_response": "text"}, ""),
        ({}, ""),
    ],
)
def test_the_stdout_of_a_shell_response_is_empty_unless_it_has_some(payload: dict, expected: str) -> None:
    assert hooks._stdout(payload) == expected


def test_a_snapshot_restores_the_base_runs_that_could_not_be_made() -> None:
    snapshot = state.Session(base_unable={"/repo": 2})
    hooks._decide(RUN, snapshot, hooks._Found([], [], []), set(), {})
    with state.session("s1") as record:
        assert record.base_unable == {"/repo": 2}


def test_a_blocked_stop_is_logged_with_its_session_and_agent(plugin_data: Path) -> None:
    hooks._decide(RUN, state.Session(), hooks._Found([HARD], [], []), set(), {})
    entry = json.loads((plugin_data / "blocks.jsonl").read_text(encoding="utf-8"))
    assert {key: value for key, value in entry.items() if key != "date"} == {
        "session": "s1",
        "agent": "main",
        "verdict": "fix",
        "count": 1,
        "rules": {"test-failure": 1},
    }


def test_a_second_source_edit_owed_at_the_main_stop_blocks_with_the_reason(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_ORCHESTRATION", "on")
    first = repository / "src" / "a.py"
    second = repository / "src" / "b.py"
    first.write_text("x = 2\n", encoding="utf-8")
    second.write_text("y = 2\n", encoding="utf-8")
    record = state.Session(turn_texts={str(first): "x = 1\n", str(second): "y = 1\n"})
    answer = hooks._edits_owed(record, state.MAIN, {})
    assert answer is not None
    assert answer["decision"] == "block"
    assert answer["reason"].startswith("quality-gates: the main chat already changed a.py in this turn, and b.py is a second source file.")
    assert answer["reason"].endswith("The change is already in the tree: put the file back as it was before it, then delegate.")


def _first_source_changed(repository: Path) -> Path:
    first = repository / "src" / "a.py"
    second = repository / "src" / "b.py"
    first.write_text("x = 1\n", encoding="utf-8")
    second.write_text("y = 1\n", encoding="utf-8")
    assert hooks._second_source({}, first, "x = 2\n") is None
    first.write_text("x = 2\n", encoding="utf-8")
    return second


def test_a_second_source_file_in_the_same_turn_is_refused_with_the_first_one_named(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_ORCHESTRATION", "on")
    second = _first_source_changed(repository)
    reason = hooks._second_source({}, second, "y = 2\n")
    assert reason is not None
    assert reason.startswith("quality-gates: the main chat already changed a.py in this turn, and b.py is a second source file.")


def test_a_new_user_prompt_lets_the_second_source_file_be_edited(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_ORCHESTRATION", "on")
    second = _first_source_changed(repository)
    hooks.user_prompt({})
    assert hooks._second_source({}, second, "y = 2\n") is None
