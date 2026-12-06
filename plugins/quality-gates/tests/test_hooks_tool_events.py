from pathlib import Path

import pytest

from quality_gates import hooks, main_edits, state, trace
from quality_gates.violation import Violation
from tests.support import hook
from tests.test_hooks import edit, edit_payload, stop

SESSION = "s1"
TOOL_USE = "toolu_1"
MODULE = "src/mod.py"
OTHER = "src/other.py"
VIOLATING = "def f(a):\n    return 1\n"
CLEAN = "def f(a):\n    return a\n"
BIG = "".join(f"VALUE_{number} = {number}\n" for number in range(25))
ARGUMENT = "ARG001: Unused function argument: `a`"
EDIT_BLOCK = "quality-gates: fix these in mod.py now.\n"
SHELL_BLOCK = "quality-gates: a shell command changed Python; fix these now.\n"
STOP_BLOCK = "quality-gates blocked this stop:\n"
STOP_TAIL = (
    "\nFix each one. If one cannot be fixed, end your reply with one line per violation, `path: rule: why it stays`; "
    "the next stop lets it through and the pull request will show that line."
)
REVIEWER = "quality-gates:design-reviewer"
REVIEW_STOP = {"agent_id": "rev1", "agent_type": REVIEWER, "transcript_path": "", "last_assistant_message": ""}
REVIEW_REFUSAL = (
    "quality-gates: these changes have had their two design reviews. Do not start another: finish the triage "
    "of the last one, and what you change after it is listed in the pull request."
)
PR_REFUSAL = (
    "quality-gates: the pull request must show what the gates let through. "
    "Write the body to a file with this block in it, unchanged, and pass the file with --body-file:\n"
    "## Quality gates\nStill open when the session ended:\n- src/mod.py: F401 \u2014 unused"
)
COVERAGE_OFF = (
    "quality-gates asked pytest for a coverage report and this pytest has no pytest-cov. "
    "That option is off for the rest of the session: run the command again."
)
TOO_MANY_LINES = (
    "quality-gates: this takes the main chat to 25 changed source lines in mod.py in this turn, and it may change 20. "
    "A change of this size goes to an implementer subagent (harmless rules, Implementation agents): "
    "invoke the `harmless:leash` skill, write the slice's contract and spawn it. Test files stay with you. "
    "The change is already in the tree: put the file back as it was before it, then delegate."
)


def shell_payload(repository: Path, *, session: str | None = SESSION, agent: str | None = None) -> dict:
    payload: dict = {
        "cwd": str(repository),
        "tool_use_id": TOOL_USE,
        "tool_input": {"command": "make"},
        "tool_response": {"stdout": "", "stderr": ""},
    }
    if session is not None:
        payload["session_id"] = session
    if agent is not None:
        payload["agent_id"] = agent
    return payload


def write(repository: Path, name: str, text: str) -> Path:
    path = repository / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def stop_block(module: Path) -> dict:
    return {"decision": "block", "reason": f"{STOP_BLOCK}{module}:1: {ARGUMENT}{STOP_TAIL}"}


def edit_block(module: Path) -> dict:
    return {"decision": "block", "reason": f"{EDIT_BLOCK}{module}:1: {ARGUMENT}"}


def shell_block(module: Path) -> dict:
    return {"decision": "block", "reason": f"{SHELL_BLOCK}{module}:1: {ARGUMENT}"}


def test_shell_change_is_blocked_with_the_violation_it_left(repository: Path) -> None:
    hook("pre-bash", shell_payload(repository))
    module = write(repository, MODULE, VIOLATING)
    assert hook("post-bash", shell_payload(repository)) == shell_block(module)


def test_subagent_shell_change_is_owed_at_its_own_stop(repository: Path) -> None:
    hook("pre-bash", shell_payload(repository, agent="sub-1"))
    module = write(repository, MODULE, VIOLATING)
    assert hook("post-bash", shell_payload(repository, agent="sub-1")) == shell_block(module)
    assert hook("stop", {"session_id": SESSION, "agent_id": "sub-1", "transcript_path": "", "last_assistant_message": ""}) == stop_block(module)
    assert hook("stop", {"session_id": SESSION, "transcript_path": "", "last_assistant_message": ""}) is None


def test_shell_events_without_session_id_share_the_default_session(repository: Path) -> None:
    hook("pre-bash", shell_payload(repository, session=None))
    module = write(repository, MODULE, VIOLATING)
    assert hook("post-bash", shell_payload(repository, session=None)) == shell_block(module)
    assert hook("stop", {"transcript_path": "", "last_assistant_message": ""}) == stop_block(module)


def test_post_bash_without_tool_input_still_judges_the_change(repository: Path) -> None:
    hook("pre-bash", shell_payload(repository))
    module = write(repository, MODULE, VIOLATING)
    payload = shell_payload(repository)
    del payload["tool_input"]
    assert hook("post-bash", payload) == shell_block(module)


def test_pytest_without_pytest_cov_turns_the_coverage_option_off(repository: Path) -> None:
    payload = shell_payload(repository)
    payload["tool_response"] = {"stdout": "", "stderr": "pytest: error: unrecognized arguments: --cov"}
    assert hook("post-bash", payload) == {"decision": "block", "reason": COVERAGE_OFF}


@pytest.mark.parametrize(
    ("response_path", "input_path", "expected"),
    [
        (MODULE, MODULE, True),
        (MODULE, None, True),
        (None, MODULE, True),
        (MODULE, "notes.txt", True),
        ("notes.txt", MODULE, False),
        (None, None, False),
    ],
)
def test_edit_judges_the_file_named_by_the_tool_response_first(repository: Path, response_path: str | None, input_path: str | None, *, expected: bool) -> None:
    module = write(repository, MODULE, VIOLATING)
    payload = edit_payload(module, None, VIOLATING)
    if response_path is None:
        del payload["tool_response"]["filePath"]
    else:
        payload["tool_response"]["filePath"] = str(repository / response_path)
    if input_path is None:
        del payload["tool_input"]["file_path"]
    else:
        payload["tool_input"]["file_path"] = str(repository / input_path)
    answer = hook("post-edit", payload)
    assert answer == (edit_block(module) if expected else None)


def test_edit_naming_no_file_is_not_judged() -> None:
    assert hooks.post_edit({"session_id": SESSION, "tool_response": {}}) is None


def test_subagent_edit_takes_over_the_main_chats_file(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(main_edits.SWITCH, "on")
    hook("pre-edit", edit_payload(repository / MODULE, None, CLEAN))
    edit(repository / MODULE, None, CLEAN)
    edit(repository / OTHER, None, CLEAN)
    edit(repository / MODULE, CLEAN, CLEAN, agent="sub-1")
    assert stop() is None


def test_sessionless_edit_is_owed_at_the_sessionless_stop(repository: Path) -> None:
    module = write(repository, MODULE, VIOLATING)
    payload = edit_payload(module, None, VIOLATING)
    del payload["session_id"]
    assert hook("post-edit", payload) == edit_block(module)
    assert hook("stop", {"transcript_path": "", "last_assistant_message": ""}) == stop_block(module)


def two_review_rounds(repository: Path) -> None:
    edit(repository / MODULE, None, CLEAN)
    hook("stop", REVIEW_STOP | {"session_id": SESSION})
    hook("stop", REVIEW_STOP | {"session_id": SESSION})


def test_design_reviewer_is_refused_after_two_review_rounds(repository: Path) -> None:
    two_review_rounds(repository)
    refusal = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REVIEW_REFUSAL}}
    assert hook("pre-agent", {"session_id": SESSION, "tool_input": {"subagent_type": REVIEWER}}) == refusal


def test_agent_without_a_subagent_type_is_allowed_after_two_review_rounds(repository: Path) -> None:
    two_review_rounds(repository)
    assert hook("pre-agent", {"session_id": SESSION, "tool_input": {}}) is None


def test_sessionless_design_reviewer_is_refused_after_two_review_rounds(repository: Path) -> None:
    module = write(repository, MODULE, CLEAN)
    payload = edit_payload(module, None, CLEAN)
    del payload["session_id"]
    hook("post-edit", payload)
    hook("stop", REVIEW_STOP)
    hook("stop", REVIEW_STOP)
    refusal = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REVIEW_REFUSAL}}
    assert hook("pre-agent", {"tool_input": {"subagent_type": REVIEWER}}) == refusal


def test_agent_call_without_tool_input_is_allowed(repository: Path) -> None:
    assert hook("pre-agent", {"session_id": SESSION}) is None


def test_pull_request_is_refused_while_a_gate_is_open(repository: Path) -> None:
    module = repository / MODULE
    trace.record(trace.PENDING, [(Violation(str(module), 1, "F401", "unused", "anchor"), "unused")])
    command = {"session_id": SESSION, "cwd": str(repository), "tool_use_id": TOOL_USE, "tool_input": {"command": "gh pr create --title t"}}
    assert hook("pre-bash", command) == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": PR_REFUSAL}}


def test_a_main_chat_edit_keeps_the_turn_text_from_before_it(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(main_edits.SWITCH, "on")
    path = repository / MODULE
    path.parent.mkdir(parents=True, exist_ok=True)
    with state.session(SESSION) as record:
        record.turn_texts[str(path)] = CLEAN
    edit(path, CLEAN, VIOLATING)
    with state.session(SESSION) as record:
        assert record.turn_texts == {str(path): CLEAN}
