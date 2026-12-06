"""A maximum: raising it loosens, lowering it tightens; a missing value falls back to the tool default."""

import pytest

from quality_gates.config_rules import Change, higher_is_looser


@pytest.mark.parametrize(
    ("default", "before", "after", "expected"),
    [
        pytest.param(None, "5", "10", Change.LOOSEN, id="raised"),
        pytest.param(None, "20", "12", Change.TIGHTEN, id="lowered"),
        pytest.param(None, "7", "7", Change.NEUTRAL, id="unchanged"),
        pytest.param(10, None, "12", Change.LOOSEN, id="missing-before-uses-default"),
        pytest.param(10, "20", "12", Change.TIGHTEN, id="given-before-beats-default"),
        pytest.param(30, "20", "12", Change.TIGHTEN, id="given-after-beats-default"),
        pytest.param(1, "5", "7", Change.LOOSEN, id="given-after-beats-default-raised"),
        pytest.param(10, "5", None, Change.LOOSEN, id="missing-after-uses-default"),
        pytest.param(None, None, "5", Change.UNKNOWN, id="missing-before-without-default"),
        pytest.param(None, "5", None, Change.UNKNOWN, id="missing-after-without-default"),
    ],
)
def test_maximum_compares_the_values_it_is_given(
    default: float | None, before: object, after: object, expected: Change
) -> None:
    assert higher_is_looser(default)(before, after) == expected
