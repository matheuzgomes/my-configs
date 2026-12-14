from pathlib import Path

import pytest

from quality_gates.stop_policy import HARD_BLOCKS, UNANSWERED_BLOCKS, Decision, Verdict, decide, justification, left_open, reason
from quality_gates.violation import Violation


def green_violation(path: str, line: int = 1) -> Violation:
    return Violation(path, line, "tests-green", "message", "anchor")


def green_claim_reply(claim: str) -> str:
    return f"- {claim}: tests-green: why"


def run(stops: list[list[str]], hard: tuple[str, ...] = (), unjustified: tuple[str, ...] = ()) -> list[Decision]:
    record: dict = {}
    decisions: list[Decision] = []
    for keys in stops:
        decision = decide(record, keys, hard, unjustified)
        decisions.append(decision)
        record = decision.record
    return decisions


def test_a_releasable_key_blocks_once_then_is_released_at_the_second_stop():
    decisions = run([["soft-key"], ["soft-key"]])
    assert [decision.verdict for decision in decisions] == [Verdict.JUSTIFY, Verdict.RELEASE]
    assert decisions[0].blocking == ("soft-key",)
    assert decisions[1].released == ("soft-key",)
    assert decisions[1].blocking == ()


def test_an_unjustified_releasable_key_blocks_its_unanswered_budget_then_is_released_at_the_third_stop():
    decisions = run([["soft-key"]] * (UNANSWERED_BLOCKS + 1), unjustified=("soft-key",))
    assert [decision.verdict for decision in decisions] == [Verdict.JUSTIFY] * UNANSWERED_BLOCKS + [Verdict.RELEASE]
    assert all(decision.blocking == ("soft-key",) for decision in decisions[:UNANSWERED_BLOCKS])
    assert decisions[UNANSWERED_BLOCKS].released == ("soft-key",)
    assert decisions[UNANSWERED_BLOCKS].blocking == ()


def test_a_second_key_blocks_on_its_own_while_the_first_is_released_at_the_same_stop():
    decisions = run([["soft-key"], ["soft-key", "other-key"]])
    assert decisions[1].verdict == Verdict.JUSTIFY
    assert decisions[1].released == ("soft-key",)
    assert decisions[1].blocking == ("other-key",)


def test_a_hard_key_blocks_for_its_budget_then_is_left_open_at_the_fourth_stop():
    decisions = run([["hard-key"]] * (HARD_BLOCKS + 1), ("hard-key",))
    assert [decision.verdict for decision in decisions] == [Verdict.FIX] * HARD_BLOCKS + [Verdict.OPEN]
    assert decisions[HARD_BLOCKS - 1].blocking == ("hard-key",)
    assert decisions[HARD_BLOCKS].left_open == ("hard-key",)
    assert decisions[HARD_BLOCKS].blocking == ()


def test_a_hard_key_is_never_released():
    decisions = run([["hard-key"]] * (HARD_BLOCKS + 1), ("hard-key",))
    assert all(decision.released == () for decision in decisions)


def test_a_key_that_disappears_and_comes_back_starts_its_budget_again():
    decisions = run([["soft-key"], [], ["soft-key"]])
    assert decisions[1].verdict == Verdict.CLEAN
    assert decisions[2].verdict == Verdict.JUSTIFY
    assert decisions[2].record == {"seen": {"soft-key": 1}}


def test_a_mixed_stop_justifies_when_a_releasable_key_is_at_its_first_block():
    decisions = run([["hard-key", "soft-key"]] * 2, ("hard-key",))
    assert decisions[0].verdict == Verdict.JUSTIFY
    assert decisions[0].blocking == ("hard-key", "soft-key")


def test_a_mixed_stop_releases_the_releasable_key_and_still_blocks_on_the_hard_one():
    decisions = run([["hard-key", "soft-key"]] * 2, ("hard-key",))
    assert decisions[1].verdict == Verdict.FIX
    assert decisions[1].released == ("soft-key",)
    assert decisions[1].blocking == ("hard-key",)
    assert decisions[1].left_open == ()


def test_a_stop_with_only_left_open_keys_is_open_with_nothing_blocking():
    decisions = run([["hard-key"]] * (HARD_BLOCKS + 1), ("hard-key",))
    assert decisions[-1].verdict == Verdict.OPEN
    assert decisions[-1].blocking == ()


def test_the_previous_record_shape_is_read_as_an_empty_seen():
    decision = decide({"count": 2, "last": ["soft-key"]}, ["soft-key"])
    assert decision.verdict == Verdict.JUSTIFY
    assert decision.record == {"seen": {"soft-key": 1}}


def test_no_keys_is_clean():
    decision = decide({}, [])
    assert decision.verdict == Verdict.CLEAN
    assert decision.record == {"seen": {}}


def test_left_open_names_the_count_and_the_stall():
    assert left_open(2) == f"quality-gates left 2 violation(s) open after {HARD_BLOCKS} blocks without progress"


def test_the_head_is_the_same_at_every_count():
    assert reason(Verdict.FIX, "listing").splitlines()[0] == "quality-gates blocked this stop:"


def test_the_justify_tail_asks_for_one_line_per_violation():
    tail = reason(Verdict.JUSTIFY, "listing").splitlines()[-1]
    assert tail == (
        "Fix each one. When the task is done and one still cannot be fixed, end your reply with one line per violation, "
        "`path: rule: why it stays`; the next stop lets it through. "
        "While the task still has steps left, keep working: the next stop asks again."
    )


def test_the_fix_tail_asks_for_a_resolution():
    assert reason(Verdict.FIX, "listing").splitlines()[-1] == "Resolve each one before you finish."


def test_the_never_pass_sentence_names_the_hard_rules():
    tail = reason(Verdict.FIX, "listing", ["rule-a", "rule-b"]).splitlines()[-1]
    assert tail == "Resolve each one before you finish. These never pass: rule-a, rule-b."


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        pytest.param("- src/a.py: tests-green: needs a GCP project", "needs a GCP project", id="a_reply_line_gives_its_why_for_the_violation_file_and_rule"),
        pytest.param("src/a.py is blocked by tests-green", None, id="a_reply_without_the_line_shape_justifies_nothing"),
        pytest.param("- src/b.py: tests-green: needs a GCP project", None, id="a_reply_for_another_file_justifies_nothing"),
        pytest.param("- src/a.py: no-comments: needs a GCP project", None, id="a_reply_for_another_rule_justifies_nothing"),
        pytest.param("- src/a.py: tests-green:", None, id="a_reply_without_a_why_justifies_nothing"),
        pytest.param("- other/src/a.py: tests-green: needs a GCP project", None, id="a_reply_for_a_longer_path_justifies_nothing"),
        pytest.param("- lib/a.py: tests-green: needs a GCP project", None, id="a_reply_for_a_different_directory_justifies_nothing"),
        pytest.param("- src/a.py: tests-green: SubagentHandback is the only tool I can call now", None, id="a_why_about_the_handback_tool_justifies_nothing"),
    ],
)
def test_a_reply_line_justifies_only_when_it_names_the_file_and_rule_with_a_why(repository: Path, reply: str, expected: str | None) -> None:
    assert justification(reply, green_violation(str(repository / "src" / "a.py"))) == expected


def test_the_last_matching_reply_line_gives_the_why(repository: Path) -> None:
    reply = "- src/a.py: tests-green: first\n- src/a.py: tests-green: second"
    assert justification(reply, green_violation(str(repository / "src" / "a.py"))) == "second"


def test_a_releasable_key_listed_as_unjustified_keeps_blocking():
    decision = decide({"seen": {"soft-key": 1}}, ["soft-key"], unjustified=("soft-key",))
    assert decision.blocking == ("soft-key",)
    assert decision.released == ()


@pytest.mark.parametrize(
    ("claim", "line", "expected"),
    [
        ("src/a.py:3", 3, "why"),
        ("src/a.py:3", 4, None),
        ("`src/a.py:3-9`", 5, "why"),
        ("`src/a.py:3-9`", 3, "why"),
        ("`src/a.py:3-9`", 9, "why"),
        ("`src/a.py:3-9`", 10, None),
        ("`src/a.py:3-9`", 2, None),
        ("src/a.py", 3, None),
        ("src/a.py", 1, "why"),
    ],
)
def test_a_line_claim_names_only_the_lines_it_covers(repository: Path, claim: str, line: int, expected: str | None) -> None:
    assert justification(green_claim_reply(claim), green_violation(str(repository / "src" / "a.py"), line)) == expected


def test_an_absolute_claim_names_the_file_by_its_full_path(repository: Path) -> None:
    source = str(repository / "src" / "a.py")
    assert justification(green_claim_reply(source), green_violation(source)) == "why"


@pytest.mark.parametrize(
    ("claim", "expected"),
    [("src/a.py", "why"), ("a.py", None), ("other/src/a.py", None)],
)
def test_a_relative_claim_names_the_file_by_its_path_in_the_repository(repository: Path, claim: str, expected: str | None) -> None:
    assert justification(green_claim_reply(claim), green_violation(str(repository / "src" / "a.py"))) == expected


def test_the_repository_root_is_named_by_its_absolute_path_or_a_dot(repository: Path) -> None:
    root = green_violation(str(repository))
    assert justification(green_claim_reply(str(repository)), root) == "why"
    assert justification(green_claim_reply("."), root) == "why"


def test_a_file_outside_every_repository_is_named_only_by_its_absolute_path(tmp_path: Path) -> None:
    outside = str(tmp_path / "x.py")
    assert justification(green_claim_reply("x.py"), green_violation(outside)) is None
    assert justification(green_claim_reply(outside), green_violation(outside)) == "why"


@pytest.mark.parametrize(("reply", "expected"), [("src/m.py:2: review-triage: why", "why"), ("m.py:2: review-triage: why", None)])
def test_a_violation_with_a_relative_path_is_named_by_that_same_path(reply: str, expected: str | None):
    assert justification(reply, Violation("src/m.py", 2, "review-triage", "message", "anchor")) == expected
