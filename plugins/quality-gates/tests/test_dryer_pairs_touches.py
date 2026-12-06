import pytest
from dryer.model import Duplicate, Span

from quality_gates import dryer_pairs
from quality_gates.dryer_pairs import Form, Placed

SHARED = frozenset({1, 2, 3})
TOUCHING_FORM = Form("a.py", "py", 5, 10, 3, frozenset({1}))


@pytest.mark.parametrize(
    ("spans", "expected"),
    [
        ([("a.py", 6, 8)], True),
        ([("a.py", 10, 12)], True),
        ([("a.py", 0, 5)], True),
        ([("a.py", 11, 12)], False),
        ([("a.py", 0, 4)], False),
        ([("b.py", 6, 8)], False),
        ([], False),
    ],
)
def test_span_touches_form_only_when_same_file_and_ranges_meet(
    spans: list[tuple[str, int, int]], *, expected: bool
) -> None:
    assert dryer_pairs._touches(TOUCHING_FORM, spans) is expected


def test_duplicate_puts_the_earlier_form_on_the_left() -> None:
    later = Placed((0, 1), Form("b.py", "py", 1, 4, 3, SHARED))
    earlier = Placed((0, 0), Form("a.py", "py", 1, 4, 3, SHARED))
    pair = dryer_pairs._duplicate(later, earlier, 0.5)
    assert pair is not None
    assert pair.left == Span("a.py", 1, 4)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (
            Placed((0, 0), Form("a.py", "py", 1, 4, 3, SHARED)),
            Placed((0, 1), Form("b.py", "js", 1, 4, 3, SHARED)),
        ),
        (
            Placed((0, 0), Form("a.py", "py", 1, 4, 3, SHARED)),
            Placed((0, 1), Form("a.py", "py", 1, 4, 3, SHARED)),
        ),
    ],
)
def test_duplicate_is_none_across_languages_and_for_one_span(first: Placed, second: Placed) -> None:
    assert dryer_pairs._duplicate(first, second, 0.5) is None


def test_pair_at_the_threshold_is_reported() -> None:
    small = Placed((0, 0), Form("a.py", "py", 1, 4, 3, frozenset({1, 2})))
    large = Placed((0, 1), Form("b.py", "py", 1, 6, 5, frozenset({1, 2, 3, 4})))
    assert dryer_pairs._duplicate(small, large, 0.5) is not None


def test_reported_pair_names_language_spans_and_node_counts() -> None:
    small = Placed((0, 0), Form("a.py", "py", 1, 4, 3, frozenset({1, 2})))
    large = Placed((0, 1), Form("b.py", "py", 1, 6, 5, frozenset({1, 2, 3, 4})))
    assert dryer_pairs._duplicate(small, large, 0.5) == Duplicate(
        score=0.5,
        language="py",
        left=Span("a.py", 1, 4),
        right=Span("b.py", 1, 6),
        left_nodes=3,
        right_nodes=5,
    )
