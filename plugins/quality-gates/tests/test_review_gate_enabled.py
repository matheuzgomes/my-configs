import hashlib
from pathlib import Path

import pytest

from quality_gates import review_gate
from quality_gates.violation import Violation
from test_review_gate import say


@pytest.fixture
def edited(tmp_path: Path) -> tuple[str, dict[str, str], str]:
    path = tmp_path / "m.py"
    path.write_text("new", encoding="utf-8")
    name = str(path)
    return name, {name: "old"}, hashlib.sha256(b"new").hexdigest()[:16]


@pytest.mark.parametrize(
    ("value", "expected"),
    [("off", False), ("on", True), ("ON", True), (None, True)],
)
def test_the_switch_is_off_only_when_it_says_off(monkeypatch: pytest.MonkeyPatch, value: str | None, *, expected: bool):
    monkeypatch.delenv(review_gate.SWITCH, raising=False)
    if value is not None:
        monkeypatch.setenv(review_gate.SWITCH, value)
    assert review_gate.enabled() is expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("design-reviewer", True),
        ("quality-gates:design-reviewer", True),
        ("a:b:design-reviewer", True),
        ("design-reviewer:x", False),
        ("other-reviewer", False),
        ("", False),
    ],
)
def test_a_name_is_the_reviewer_after_its_last_namespace_colon(name: str, *, expected: bool):
    assert review_gate.is_reviewer_name(name) is expected


def test_a_payload_without_agent_type_is_not_the_reviewer():
    assert review_gate.is_reviewer({}) is False


def test_a_payload_naming_the_namespaced_reviewer_is_the_reviewer():
    assert review_gate.is_reviewer({"agent_type": "quality-gates:design-reviewer"}) is True


def test_fingerprint_names_only_the_files_that_differ_from_their_original(tmp_path: Path):
    changed = tmp_path / "changed.py"
    changed.write_text("new", encoding="utf-8")
    same = tmp_path / "same.py"
    same.write_text("kept", encoding="utf-8")
    originals = {
        str(changed): "old",
        str(same): "kept",
        str(tmp_path / "deleted.py"): "gone",
    }
    assert review_gate.fingerprint(originals) == {str(changed): hashlib.sha256(b"new").hexdigest()[:16]}


def test_owed_asks_for_a_review_at_line_one_of_each_changed_file(edited: tuple[str, dict[str, str], str]):
    name, originals, digest = edited
    assert review_gate.owed(originals, {}, {}) == [
        Violation(name, 1, review_gate.REVIEW_RULE, review_gate.REVIEW_MESSAGE, digest),
    ]


def test_owed_with_no_findings_recorded_owes_nothing(edited: tuple[str, dict[str, str], str]):
    name, originals, digest = edited
    review = {"files": {name: digest}, "rounds": 1}
    assert review_gate.owed(originals, review, {}) == []


def test_a_triage_line_starting_the_next_reply_counts_for_its_finding(
    tmp_path: Path, edited: tuple[str, dict[str, str], str]
):
    name, originals, digest = edited
    transcript = tmp_path / "main.jsonl"
    say(transcript, "done\nsrc/m.py:1")
    payload = {"transcript_path": str(transcript), "last_assistant_message": ": accepted: fixed"}
    review = {"files": {name: digest}, "rounds": 1, "findings": ["src/m.py:1"], "offset": 0}
    assert review_gate.owed(originals, review, payload) == []


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("src/m.py:1: accepted: why", True),
        ("src/m.py:1: Accepted: why", True),
        ("src/m.py:1: REJEITADO: porque", True),
        ("src/m.py:1: maybe: why", False),
        ("src/m.py:12: accepted: why", False),
        ("nothing here", False),
    ],
)
def test_a_finding_is_triaged_by_its_exact_token_and_any_case_verdict(said: str, *, expected: bool):
    assert review_gate._triaged("src/m.py:1", said) is expected


@pytest.mark.parametrize(
    ("finding", "path", "line"),
    [("src/m.py:12", "src/m.py", 12), ("pkg:x/m.py:7-9", "pkg:x/m.py", 7)],
)
def test_an_untriaged_finding_points_at_its_path_and_first_line(finding: str, path: str, line: int):
    assert review_gate._untriaged(finding) == Violation(
        path, line, review_gate.TRIAGE_RULE, review_gate.TRIAGE_MESSAGE.format(finding=finding), finding
    )
