import time
import json
from pathlib import Path

import pytest

from quality_gates import hooks, review_gate, state, trace
from quality_gates.stop_policy import UNANSWERED, Decision, Verdict
from quality_gates.violation import Violation
from tests import test_valve
from tests.support import hook
from tests.test_hooks import CLEAN, edit, edit_payload, stop, stop_payload

pytestmark = pytest.mark.usefixtures("analyzer_memo")


def working_of(session_id: str) -> set[str]:
    with state.session(session_id) as record:
        return set(record.working)


def test_a_subagent_sign_of_life_without_a_session_id_is_kept_under_the_empty_session() -> None:
    hooks._note_running("pre-edit", {"agent_id": "a1"})
    assert working_of("") == {"a1"}


def test_a_stop_event_does_not_note_its_subagent_as_working() -> None:
    hooks._note_running("stop", {"session_id": "s1", "agent_id": "a1"})
    assert working_of("s1") == set()


def test_a_blocked_subagent_stop_marks_the_subagent_as_working() -> None:
    hooks._track("s1", "a1", {"decision": "block", "reason": "fix it"})
    assert working_of("s1") == {"a1"}


def test_the_design_reviewer_stop_ends_its_subagent_working_mark() -> None:
    hooks._note_running("pre-edit", {"session_id": "s1", "agent_id": "a1"})
    payload = stop_payload(agent="a1") | {"agent_type": review_gate.REVIEWER}
    assert hook("stop", payload) is None
    assert working_of("s1") == set()


@pytest.mark.parametrize(
    ("payload", "session"),
    [({"session_id": "s1"}, "s1"), ({}, "")],
)
def test_a_let_through_violation_is_logged_under_its_session_id(repository: Path, plugin_data: Path, payload: dict, session: str) -> None:
    violation = Violation(str(repository / "src" / "m.py"), 2, "no-comments", "a comment", "anchor")
    decision = Decision(Verdict.RELEASE, {}, released=(violation.key,))
    hooks._release(decision, [violation], {violation.key: "the client asked"}, payload)
    logged = [json.loads(line) for line in (plugin_data / "released.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(entry["session"], entry["rule"]) for entry in logged] == [(session, "no-comments")]


def test_a_stop_without_a_session_id_judges_an_edit_made_without_one(repository: Path) -> None:
    path = repository / "src" / "m.py"
    path.write_text("def total(values):\n    # add them up\n    return sum(values)\n", encoding="utf-8")
    edit_event = edit_payload(path, CLEAN, path.read_text(encoding="utf-8"))
    edit_event.pop("session_id")
    hook("post-edit", edit_event)
    blocked = stop_payload()
    blocked.pop("session_id")
    answer = hook("stop", blocked)
    assert answer is not None
    assert answer["decision"] == "block"


def test_run_gives_the_event_its_budget_then_clears_it(monkeypatch: pytest.MonkeyPatch) -> None:
    left: list[float] = []
    monkeypatch.setitem(hooks.HANDLERS, "user-prompt", lambda payload: left.append(hooks.tools._DEADLINE.get() - time.monotonic()))
    hooks.run("user-prompt", {"session_id": "s1"})
    assert 4 < left[0] <= 5
    assert hooks.tools._DEADLINE.get() is None


def test_a_violation_the_reply_never_justifies_is_released_at_the_third_stop(repository: Path, plugin_data: Path) -> None:
    edit(repository / "src" / "m.py", CLEAN, "def total(values):\n    # add them up\n    return sum(values)\n")
    answers: list[dict | None] = [stop() for _ in range(3)]
    assert [answer["decision"] for answer in answers[:2] if answer] == ["block", "block"]
    assert "decision" not in (answers[2] or {})
    logged = [json.loads(line) for line in (plugin_data / "released.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(entry["rule"], entry["justification"]) for entry in logged] == [("no-comments", UNANSWERED)]


def test_run_does_not_note_a_subagent_for_a_stop_event(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(hooks.HANDLERS, "stop", lambda payload: None)
    hooks.run("stop", {"session_id": "s1", "agent_id": "a1"})
    assert working_of("s1") == set()


def test_run_reports_a_check_skipped_by_its_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    def skipping(payload: dict) -> None:
        hooks.tools.skip("x")

    monkeypatch.setitem(hooks.HANDLERS, "user-prompt", skipping)
    answer = hooks.run("user-prompt", {"session_id": "s1"})
    assert answer == {"systemMessage": "quality-gates could not run these checks, so they passed without checking: x"}


def test_a_change_after_two_reviews_is_traced_with_its_anchor(repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")
    transcript = tmp_path / "main.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n", encoding="utf-8")
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    test_valve.review(transcript, "## Checked\nPrivacy, contracts, design.")
    test_valve.review(transcript, "## Checked\nPrivacy, contracts, design.")
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    assert stop() is None
    traced = [(entry["file"], entry["rule"], entry["anchor"], entry["note"], entry["kind"]) for entry in trace._read(repository)]
    assert traced == [("src/m.py", review_gate.REVIEW_RULE, "after the last review", hooks.UNREVIEWED, "released")]
