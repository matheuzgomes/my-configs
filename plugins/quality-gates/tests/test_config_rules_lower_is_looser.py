from typing import Any

import pytest

from quality_gates.config_rules import Change, _level, _ranked_change, lower_is_looser, ranked

LEVELS: tuple[str, ...] = ("none", "information", "warning", "error")


@pytest.mark.parametrize(
    ("default", "before", "after", "expected"),
    [
        (None, 5, 3, Change.LOOSEN),
        (None, 3, 5, Change.TIGHTEN),
        (None, 4, 4, Change.NEUTRAL),
        (10, None, 8, Change.LOOSEN),
        (10, 5, None, Change.TIGHTEN),
    ],
)
def test_lowering_a_minimum_loosens_and_raising_it_tightens(
    default: float | None, before: Any, after: Any, expected: Change
) -> None:
    assert lower_is_looser(default)(before, after) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("error", "warning", Change.LOOSEN),
        ("warning", "error", Change.TIGHTEN),
        ("warning", "warning", Change.NEUTRAL),
    ],
)
def test_ranked_compares_levels_by_their_position(before: str, after: str, expected: Change) -> None:
    assert ranked(LEVELS)(before, after) == expected


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (None, "warning"),
        ("warning", None),
        (None, None),
        ("warning", "bogus"),
    ],
)
def test_a_missing_or_unknown_level_makes_the_change_unknown(before: object, after: object) -> None:
    assert _ranked_change(LEVELS, before, after) == Change.UNKNOWN


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, 3),
        (False, 0),
        ("Warning", 2),
        ("  ERROR ", 3),
        (None, None),
        ("bogus", None),
    ],
)
def test_level_maps_booleans_and_names_to_positions(value: object, expected: int | None) -> None:
    assert _level(LEVELS, value) == expected
