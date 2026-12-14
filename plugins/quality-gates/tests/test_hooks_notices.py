import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from quality_gates import hooks, tools, trace

NOTICE = "quality-gates could not run these checks, so they passed without checking: "


@pytest.fixture(autouse=True)
def cleared_skips() -> Iterator[None]:
    tools.clear_skipped()
    yield
    tools.clear_skipped()


def test_a_skipped_check_is_listed_as_not_checked_in_the_pull_request_block(repository: Path, plugin_data: Path) -> None:
    tools.skip("the shell watch")
    hooks.with_notices(None, {"session_id": "s1", "cwd": str(repository / "src"), "hook_event_name": "PostToolUse"})
    assert trace.block(repository) == "## Quality gates\nNot checked:\n- .: not-checked — the shell watch"


def test_a_payload_without_tool_input_is_not_judged() -> None:
    assert hooks.pre_edit({}) is None


def test_an_edit_without_a_file_path_is_not_judged(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(repository)
    assert hooks.pre_edit({"tool_input": {"content": "x = 1\n"}}) is None


def test_an_edit_that_does_not_apply_to_a_missing_ci_workflow_is_not_judged(repository: Path) -> None:
    payload = {
        "tool_input": {
            "file_path": str(repository / ".github" / "workflows" / "ci.yml"),
            "old_string": "X",
            "new_string": "Y",
        }
    }
    assert hooks.pre_edit(payload) is None


def test_loosening_a_coverage_minimum_is_denied_with_its_key(repository: Path) -> None:
    config = repository / "pyproject.toml"
    config.write_text("[tool.coverage.report]\nfail_under = 90\n", encoding="utf-8")
    payload = {
        "tool_input": {
            "file_path": str(config),
            "old_string": "fail_under = 90",
            "new_string": "fail_under = 80",
        }
    }
    assert hooks.pre_edit(payload) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "quality-gates: this edit loosens a gate (tool.coverage.report.fail_under). "
                "Claude never loosens gate config: fix the code the gate flags, "
                "or tell the developer why the config should change."
            ),
        }
    }


@pytest.mark.parametrize(
    ("payload", "session_file"),
    [({"session_id": "s1"}, "s1.json"), ({}, "unknown.json")],
)
def test_the_notice_is_recorded_in_the_session_file_of_its_payload(
    payload: dict[str, str], session_file: str, plugin_data: Path
) -> None:
    tools.skip("alpha-check")
    hooks.with_notices(None, payload)
    record = json.loads((plugin_data / "sessions" / session_file).read_text(encoding="utf-8"))
    assert record["warned"] == ["alpha-check"]


def test_the_notice_names_each_unrun_check_once_in_sorted_order() -> None:
    tools.skip("beta-check")
    tools.skip("alpha-check")
    assert hooks.with_notices(None, {"session_id": "s1"}) == {"systemMessage": NOTICE + "alpha-check, beta-check"}


def test_a_post_tool_use_notice_also_reaches_claude() -> None:
    tools.skip("alpha-check")
    assert hooks.with_notices(None, {"session_id": "s1", "hook_event_name": "PostToolUse"}) == {
        "systemMessage": NOTICE + "alpha-check",
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": NOTICE + "alpha-check"},
    }


def test_a_failure_notice_joins_the_context_the_answer_already_gives() -> None:
    tools.skip("alpha-check")
    answer = {"hookSpecificOutput": {"hookEventName": "PostToolUseFailure", "additionalContext": "fix these"}}
    assert hooks.with_notices(answer, {"session_id": "s1", "hook_event_name": "PostToolUseFailure"}) == {
        "systemMessage": NOTICE + "alpha-check",
        "hookSpecificOutput": {"hookEventName": "PostToolUseFailure", "additionalContext": "fix these\n" + NOTICE + "alpha-check"},
    }


def test_a_blocking_answer_carries_the_notice_in_its_reason() -> None:
    tools.skip("alpha-check")
    answer = {"decision": "block", "reason": "fix these"}
    assert hooks.with_notices(answer, {"session_id": "s1", "hook_event_name": "Stop"}) == {
        "decision": "block",
        "reason": "fix these\n" + NOTICE + "alpha-check",
        "systemMessage": NOTICE + "alpha-check",
    }


def test_the_notice_is_appended_to_an_existing_system_message() -> None:
    tools.skip("alpha-check")
    assert hooks.with_notices({"systemMessage": "earlier"}, {"session_id": "s1"}) == {
        "systemMessage": "earlier\n" + NOTICE + "alpha-check"
    }
