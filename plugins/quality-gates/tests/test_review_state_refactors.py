import pytest

from quality_gates import review_gate


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({}, False),
        ({"agent_type": None}, False),
        ({"agent_type": ""}, False),
        ({"agent_type": "quality-gates:design-reviewer"}, True),
    ],
)
def test_is_reviewer_reads_only_a_present_agent_type(payload: dict, *, expected: bool) -> None:
    assert review_gate.is_reviewer(payload) is expected


def test_a_review_without_a_round_count_reads_it_as_zero_and_still_asks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review_gate, "MAX_ROUNDS", 1)
    review = {"files": {"a.py": "digest"}}
    assert review_gate.asks_review(review, ["a.py"]) is True
