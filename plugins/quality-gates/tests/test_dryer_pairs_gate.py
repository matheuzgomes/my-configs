from collections.abc import Callable

import pytest
from dryer.model import Duplicate, Span

from quality_gates import dryer_pairs
from quality_gates.dryer_pairs import Form, Placed

THRESHOLD = 0.75


def _pair(left: int, right: int) -> tuple[Placed, Placed]:
    return (
        Placed((0, 0), Form("a.py", "py", 1, 4, 3, frozenset(range(left)))),
        Placed((0, 1), Form("b.py", "py", 1, 4, 3, frozenset(range(right)))),
    )


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (2, 4, None),
        (4, 2, None),
        (3, 4, Duplicate(score=0.75, language="py", left=Span("a.py", 1, 4), right=Span("b.py", 1, 4), left_nodes=3, right_nodes=3)),
        (4, 3, Duplicate(score=0.75, language="py", left=Span("a.py", 1, 4), right=Span("b.py", 1, 4), left_nodes=3, right_nodes=3)),
    ],
    ids=["small-first-skipped", "small-second-skipped", "at-the-threshold-measured", "at-the-threshold-reversed-measured"],
)
def test_the_size_gate_skips_the_jaccard_of_forms_whose_sizes_cannot_reach_the_threshold(
    left: int, right: int, expected: Duplicate | None
) -> None:
    first, second = _pair(left, right)
    assert dryer_pairs._duplicate(first, second, THRESHOLD) == expected


@pytest.mark.parametrize(("left", "right", "called"), [(1, 4, False), (3, 4, True)], ids=["gated-out", "gated-in"])
def test_jaccard_runs_only_for_pairs_the_size_gate_lets_through(
    monkeypatch: pytest.MonkeyPatch, left: int, right: int, *, called: bool
) -> None:
    measure: Callable[[frozenset[int], frozenset[int]], float] = dryer_pairs.jaccard
    calls: list[int] = []

    def counting(first: frozenset[int], second: frozenset[int]) -> float:
        calls.append(1)
        return measure(first, second)

    monkeypatch.setattr(dryer_pairs, "jaccard", counting)
    first, second = _pair(left, right)
    dryer_pairs._duplicate(first, second, THRESHOLD)
    assert len(calls) == (1 if called else 0)


def test_a_measured_pair_below_the_threshold_is_not_reported() -> None:
    first = Placed((0, 0), Form("a.py", "py", 1, 4, 3, frozenset({1, 2, 3})))
    second = Placed((0, 1), Form("b.py", "py", 1, 4, 3, frozenset({3, 4, 5})))
    assert dryer_pairs._duplicate(first, second, THRESHOLD) is None
