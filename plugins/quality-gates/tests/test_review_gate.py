import hashlib
import json
from pathlib import Path

import pytest

from quality_gates import environment, hooks, review_gate, stop_policy, trace
from quality_gates.hooks import REVIEW_NEXT
from test_hooks import CLEAN, COMMENTED, edit, hook

pytestmark = pytest.mark.usefixtures("analyzer_memo")

REPORT = "## Important\n- src/m.py:1 — the total leaks the payload. Log the id only.\n\n## Nits\n- `src/m.py:2` — vague name. Rename it.\n"


@pytest.fixture(autouse=True)
def review_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")


@pytest.fixture
def transcript(tmp_path: Path) -> Path:
    path = tmp_path / "main.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n", encoding="utf-8")
    return path


def say(transcript: Path, text: str) -> None:
    entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
    with transcript.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(entry) + "\n")


def review(transcript: Path, report: str) -> dict | None:
    payload = {
        "session_id": "s1",
        "agent_id": "r1",
        "agent_type": "quality-gates:design-reviewer",
        "transcript_path": str(transcript),
        "last_assistant_message": report,
    }
    return hook("stop", payload)


def stop(transcript: Path) -> dict | None:
    return hook("stop", {"session_id": "s1", "transcript_path": str(transcript)})


def rules(answer: dict | None) -> list[str]:
    reason = (answer or {}).get("reason", "")
    return [line.split(": ")[1] for line in reason.splitlines() if line.startswith(("src/", "/"))]


def test_a_change_without_a_review_blocks_the_main_stop(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    assert rules(stop(transcript)) == ["design-review"]


def test_a_stop_held_by_another_gate_says_a_design_review_comes_next(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, COMMENTED)
    reason = stop(transcript)["reason"]
    assert "no-comments" in reason
    assert reason.endswith(REVIEW_NEXT)


@pytest.mark.parametrize(
    ("text", "agent"),
    [pytest.param(CLEAN, None, id="the-review-itself-is-owed"), pytest.param(COMMENTED, "a1", id="a-subagent-owes-no-review")],
)
def test_no_hint_when_no_review_waits_behind_the_block(repository: Path, transcript: Path, text: str, agent: str | None):
    edit(repository / "src" / "m.py", None, text, agent)
    payload = {"session_id": "s1", "transcript_path": str(transcript)} | ({"agent_id": agent} if agent else {})
    assert REVIEW_NEXT not in hook("stop", payload)["reason"]


def test_a_subagent_stop_owes_no_review(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN, agent="a1")
    assert hook("stop", {"session_id": "s1", "agent_id": "a1", "transcript_path": str(transcript)}) is None


def test_a_finding_left_without_triage_blocks_once_then_is_released_at_the_second_stop(repository: Path, transcript: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    assert review(transcript, REPORT) is None
    answer = stop(transcript)
    assert rules(answer) == ["review-triage", "review-triage"]
    assert [line for line in answer["reason"].splitlines() if "review-triage" in line][0].startswith("src/m.py:1:")
    say(transcript, "src/m.py:1: accepted: logging the id instead\nsrc/m.py:2: review-triage: logging the id instead")
    assert rules(stop(transcript)) == []
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert [key.split("\x1f")[1] for key in session["released"]] == ["review-triage"]
    logged = [json.loads(line) for line in (plugin_data / "released.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [entry["justification"] for entry in logged] == ["logging the id instead"]


@pytest.mark.parametrize(
    "said",
    [
        pytest.param("- `src/m.py:1`: rejected. kept on purpose\n- `src/m.py:2`: accepted. fixed", id="list-with-backticks-and-a-full-stop"),
        pytest.param("**src/m.py:1**: rejected: kept on purpose\n**src/m.py:2**: accepted: fixed", id="bold-token"),
    ],
)
def test_a_triage_line_in_markdown_counts(repository: Path, transcript: Path, said: str):
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    say(transcript, said)
    assert rules(stop(transcript)) == []


def test_a_triage_written_before_the_review_does_not_count(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    say(transcript, "src/m.py:1: rejected: no\nsrc/m.py:2: rejected: no")
    review(transcript, REPORT)
    assert rules(stop(transcript)) == ["review-triage", "review-triage"]


def test_a_record_in_the_old_line_mark_format_counts_only_triage_after_the_mark(repository: Path, transcript: Path, plugin_data: Path):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    say(transcript, "src/m.py:1: rejected: written before the review")
    record = {
        "originals": {str(path): ""},
        "review": {"files": {str(path): hashlib.sha256(CLEAN.encode()).hexdigest()[:16]}, "findings": ["src/m.py:1", "src/m.py:2"], "mark": 2},
    }
    (plugin_data / "sessions").mkdir(parents=True)
    (plugin_data / "sessions" / "s1.json").write_text(json.dumps(record), encoding="utf-8")
    say(transcript, "src/m.py:2: rejected: written after the review")
    answer = stop(transcript)
    assert rules(answer) == ["review-triage"]
    assert "src/m.py:1:" in answer["reason"]
    assert "src/m.py:2:" not in answer["reason"]


def test_a_change_after_the_review_needs_another_review(repository: Path, transcript: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    assert stop(transcript) is None
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    assert rules(stop(transcript)) == ["design-review"]


def test_files_outside_a_repository_owe_no_review(tmp_path: Path, transcript: Path):
    """Outside a repository the edit is not gated at all, so no review is owed for it either."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    edit(scratch / "probe.py", None, CLEAN)
    assert stop(transcript) is None


def test_the_switch_turns_the_review_off(repository: Path, transcript: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    edit(repository / "src" / "m.py", None, CLEAN)
    assert stop(transcript) is None


def test_a_stop_without_a_review_blocks_three_times_then_stays_open_in_the_trace(repository: Path, transcript: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    answers = [stop(transcript) for _ in range(4)]
    assert [answer.get("decision") for answer in answers[:3]] == ["block"] * 3
    assert answers[2]["reason"].startswith("quality-gates blocked this stop:\n")
    assert "These never pass: design-review." in answers[2]["reason"]
    assert answers[3] == {"systemMessage": stop_policy.left_open(1)}
    assert not (plugin_data / "released.jsonl").exists()
    assert "Still open when the session ended:" in trace.block(repository)
    assert "src/m.py: design-review" in trace.block(repository)


def test_a_range_finding_is_owed_until_triaged_with_its_exact_token(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, "## Important\n- src/m.py:1-3 — the total leaks the payload. Log the id only.\n")
    say(transcript, "src/m.py:1: accepted: a first line alone does not count")
    answer = stop(transcript)
    assert rules(answer) == ["review-triage"]
    assert "src/m.py:1-3" in answer["reason"]
    say(transcript, "src/m.py:1-3: accepted: logging the id instead")
    assert stop(transcript) is None


def test_the_review_offset_lands_after_non_ascii_text(repository: Path, transcript: Path, plugin_data: Path):
    say(transcript, "não — 🚀 src/m.py:1: rejected: written before the review")
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["offset"] == transcript.stat().st_size
    say(transcript, "não — 🚀 src/m.py:2: rejected: written after the review")
    answer = stop(transcript)
    assert rules(answer) == ["review-triage"]
    assert "src/m.py:1:" in answer["reason"]
    assert "src/m.py:2:" not in answer["reason"]


@pytest.mark.parametrize("cursor", ["offset", "mark"])
def test_a_triage_before_the_review_with_non_ascii_text_never_counts(repository: Path, transcript: Path, plugin_data: Path, cursor: str):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    say(transcript, "não — 🚀 src/m.py:1: rejected: written before the review")
    position = transcript.stat().st_size if cursor == "offset" else len(transcript.read_text(encoding="utf-8").splitlines())
    say(transcript, "src/m.py:2: rejected: written after the review")
    record = {
        "originals": {str(path): ""},
        "review": {
            "files": {str(path): hashlib.sha256(CLEAN.encode()).hexdigest()[:16]},
            "findings": ["src/m.py:1", "src/m.py:2"],
            cursor: position,
        },
    }
    (plugin_data / "sessions").mkdir(parents=True)
    (plugin_data / "sessions" / "s1.json").write_text(json.dumps(record), encoding="utf-8")
    answer = stop(transcript)
    assert rules(answer) == ["review-triage"]
    assert "src/m.py:1:" in answer["reason"]
    assert "src/m.py:2:" not in answer["reason"]


def test_after_two_reviews_a_third_change_asks_for_no_review(repository: Path, transcript: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    edit(path, CLEAN + "\n\nVALUE = 1\n", CLEAN + "\n\nVALUE = 2\n")
    assert stop(transcript) is None


def test_after_two_reviews_the_findings_of_the_second_still_need_triage(repository: Path, transcript: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, REPORT)
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    review(transcript, "## Important\n- src/m.py:1 — the total leaks the payload. Log the id only.\n")
    edit(path, CLEAN + "\n\nVALUE = 1\n", CLEAN + "\n\nVALUE = 2\n")
    assert rules(stop(transcript)) == ["review-triage"]
    say(transcript, "src/m.py:1: accepted: logging the id instead")
    assert stop(transcript) is None


def test_a_review_before_any_edit_does_not_use_up_a_round(repository: Path, transcript: Path, plugin_data: Path):
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 0
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 1


def test_two_reviewer_stops_count_two_rounds(repository: Path, transcript: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 2


def test_a_reviewer_stop_after_a_new_file_starts_again_at_one_round(repository: Path, transcript: Path, plugin_data: Path):
    two_counted_reviews(repository, transcript)
    edit(repository / "src" / "n.py", None, CLEAN)
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 1


def test_a_reviewer_stop_after_a_second_edit_of_the_reviewed_file_counts_the_second_round(repository: Path, transcript: Path, plugin_data: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, REPORT)
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 2


def start_agent(subagent_type: str) -> dict | None:
    return hook("pre-agent", {"session_id": "s1", "tool_name": "Agent", "tool_input": {"subagent_type": subagent_type, "prompt": "review"}})


def two_counted_reviews(repository: Path, transcript: Path) -> None:
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, REPORT)
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    review(transcript, REPORT)


def test_the_reviewer_may_start_before_any_review():
    assert start_agent("quality-gates:design-reviewer") is None


def test_the_reviewer_may_start_after_one_counted_review(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    assert start_agent("quality-gates:design-reviewer") is None


@pytest.mark.parametrize("name", ["quality-gates:design-reviewer", "design-reviewer"])
def test_the_reviewer_is_denied_after_two_counted_reviews(repository: Path, transcript: Path, name: str):
    two_counted_reviews(repository, transcript)
    answer = start_agent(name)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert answer["hookSpecificOutput"]["permissionDecisionReason"] == review_gate.TOO_MANY_REVIEWS


def test_another_agent_type_may_start_after_two_counted_reviews(repository: Path, transcript: Path):
    two_counted_reviews(repository, transcript)
    assert start_agent("general-purpose") is None


def test_the_reviewer_may_start_again_for_a_file_the_last_review_did_not_see(repository: Path, transcript: Path):
    two_counted_reviews(repository, transcript)
    edit(repository / "src" / "n.py", None, CLEAN)
    assert start_agent("quality-gates:design-reviewer") is None


@pytest.mark.parametrize(("changed", "expected"), [(["b.py"], True), (["a.py"], False)])
def test_asks_review_after_two_rounds_only_for_a_file_the_review_missed(*, changed: list[str], expected: bool):
    assert review_gate.asks_review({"files": {"a.py": "x"}, "rounds": 2}, changed) is expected


def test_the_switch_of_the_event_environment_wins_over_the_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    with environment.use({"QUALITY_GATES_REVIEW": "on"}, "/"):
        assert review_gate.enabled() is True


def run_shell(repository: Path, command: str, agent: str | None = None) -> dict | None:
    payload: dict = {"session_id": "s1", "cwd": str(repository), "tool_use_id": "t1", "tool_input": {"command": command}}
    if agent is not None:
        payload["agent_id"] = agent
    return hook("pre-bash", payload)


@pytest.mark.parametrize(
    "command",
    ["git commit -m wip", "git -C . commit --amend", "git add -A && git commit -m wip", "cd src\ngit -c user.name=x commit -m wip",
     "if true; then git commit -m wip; fi", "{ git --no-pager commit -m wip; }", "git --git-dir=.git commit -m wip",
     "GIT_AUTHOR_NAME=x git commit -m wip", "sudo env A=1 git commit -m wip", "git --work-tree /x commit -m wip"],
)
def test_a_commit_before_the_design_review_is_denied(repository: Path, command: str):
    edit(repository / "src" / "m.py", None, CLEAN)
    answer = run_shell(repository, command)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert answer["hookSpecificOutput"]["permissionDecisionReason"] == hooks.REVIEW_BEFORE_COMMIT


@pytest.mark.parametrize(
    ("command", "agent"),
    [
        ("git status", None),
        ("git commit-tree HEAD^{tree}", None),
        ("git commit -m wip", "sub-1"),
        ("echo 'run `git commit` later' >> notes.md", None),
        ("python3 - <<'EOF'\nprint('| `git commit` row |')\nEOF", None),
    ],
)
def test_only_the_main_chat_commit_waits_for_the_review(repository: Path, command: str, agent: str | None):
    edit(repository / "src" / "m.py", None, CLEAN)
    assert run_shell(repository, command, agent) is None


def test_a_commit_after_the_review_is_allowed_with_findings_still_untriaged(repository: Path, transcript: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    review(transcript, REPORT)
    assert run_shell(repository, "git commit -m done") is None


def test_a_commit_after_two_reviews_and_a_later_fix_is_allowed(repository: Path, transcript: Path):
    two_counted_reviews(repository, transcript)
    path = repository / "src" / "m.py"
    edit(path, CLEAN + "\n\nVALUE = 1\n", CLEAN + "\n\nVALUE = 2\n")
    assert run_shell(repository, "git commit -m done") is None


def test_the_switch_lets_a_commit_through_without_a_review(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    edit(repository / "src" / "m.py", None, CLEAN)
    assert run_shell(repository, "git commit -m wip") is None
