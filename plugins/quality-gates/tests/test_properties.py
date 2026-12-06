"""Properties of the comparators, the changed-line diff and the comment gate, checked over generated inputs.

presence and unknown are left out of the reflexive table on purpose: presence(x, x) is TIGHTEN for a present
value, and unknown is UNKNOWN for every value. Both are only asked about values that differ (config_rules.compare
calls a comparator only for a changed key), so the table lists the comparators that judge equal values.
"""

from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from quality_gates import comments, config_rules, source
from quality_gates.config_rules import Change

FLIP = {Change.LOOSEN: Change.TIGHTEN, Change.TIGHTEN: Change.LOOSEN, Change.NEUTRAL: Change.NEUTRAL}
WORDS = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=6)
WORD_LISTS = st.lists(WORDS, max_size=6, unique=True)
WORD_SETS = st.frozensets(WORDS, max_size=5)
NUMBERS = st.one_of(
    st.integers(min_value=-10_000, max_value=10_000),
    st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False),
)
FLAGS = st.one_of(st.booleans(), st.sampled_from(["true", "false", "yes", "no", "1", "0", "on", "off"]))
LEVELS = st.one_of(st.booleans(), st.sampled_from(config_rules.FOLLOW_IMPORTS))
CHECKING = st.one_of(st.booleans(), st.sampled_from(config_rules.CHECKING_MODES))
LINES = st.lists(WORDS, max_size=10).map(lambda words: "\n".join(words))
CODE_LINES = st.lists(st.sampled_from(["x = 1", "y = 2", "# old", "z = 3  # tail", "pass"]), max_size=8)

REFLEXIVE = [
    (config_rules.more_is_looser, WORD_LISTS),
    (config_rules.fewer_is_looser, WORD_LISTS),
    (config_rules.higher_is_looser(), NUMBERS),
    (config_rules.higher_is_looser(15), NUMBERS),
    (config_rules.lower_is_looser(0), NUMBERS),
    (config_rules.true_is_looser, FLAGS),
    (config_rules.false_is_looser, FLAGS),
    (config_rules.ranked(config_rules.FOLLOW_IMPORTS), LEVELS),
    (config_rules.ranked(config_rules.CHECKING_MODES), CHECKING),
    (config_rules.neutral, st.one_of(st.none(), WORDS)),
]
DIRECTIONAL = [
    (config_rules.higher_is_looser(), NUMBERS),
    (config_rules.higher_is_looser(15), NUMBERS),
    (config_rules.lower_is_looser(0), NUMBERS),
    (config_rules.true_is_looser, FLAGS),
    (config_rules.false_is_looser, FLAGS),
    (config_rules.ranked(config_rules.FOLLOW_IMPORTS), LEVELS),
    (config_rules.ranked(config_rules.CHECKING_MODES), CHECKING),
]


@settings(max_examples=200)
@pytest.mark.parametrize(("comparator", "domain"), REFLEXIVE)
@given(data=st.data())
def test_comparing_a_value_with_itself_is_neutral(comparator, domain, data):
    value = data.draw(domain)
    assert comparator(value, value) is Change.NEUTRAL


@settings(max_examples=200)
@pytest.mark.parametrize(("comparator", "domain"), DIRECTIONAL)
@given(data=st.data())
def test_a_directional_comparator_is_antisymmetric(comparator, domain, data):
    before, after = data.draw(domain), data.draw(domain)
    assert comparator(after, before) is FLIP[comparator(before, after)]


@settings(max_examples=200)
@given(base=WORD_SETS, extra=st.frozensets(WORDS, min_size=1, max_size=3))
def test_an_added_exclusion_loosens_and_its_removal_tightens(base, extra):
    fresh = extra - base
    assume(fresh)
    smaller, grown = sorted(base), sorted(base | fresh)
    assert config_rules.more_is_looser(smaller, grown) is Change.LOOSEN
    assert config_rules.more_is_looser(grown, smaller) is Change.TIGHTEN


@settings(max_examples=200)
@given(base=WORD_SETS, extra=st.frozensets(WORDS, min_size=1, max_size=3))
def test_an_added_selection_tightens_and_its_removal_loosens(base, extra):
    fresh = extra - base
    assume(fresh)
    smaller, grown = sorted(base), sorted(base | fresh)
    assert config_rules.fewer_is_looser(smaller, grown) is Change.TIGHTEN
    assert config_rules.fewer_is_looser(grown, smaller) is Change.LOOSEN


@settings(max_examples=200)
@given(before=LINES, after=LINES)
def test_changed_lines_of_identical_text_is_empty(before, after):
    assert source.changed_lines(before, before) == frozenset()
    assert source.changed_lines(after, after) == frozenset()


@settings(max_examples=200)
@given(before=LINES, after=LINES)
def test_changed_lines_only_names_lines_of_the_new_text(before, after):
    total = len(after.splitlines())
    assert all(1 <= line <= total for line in source.changed_lines(before, after))


@settings(max_examples=200)
@given(lines=CODE_LINES)
def test_comments_reports_nothing_when_nothing_changed(lines):
    text = "\n".join(lines)
    assert comments.comments(Path("m.py"), text, text, source.changed_lines(text, text)) == []
    everything = frozenset(range(1, len(lines) + 1))
    assert comments.comments(Path("m.py"), text, text, everything) == []


@settings(max_examples=200)
@given(lines=CODE_LINES)
def test_comments_reports_a_newly_added_comment(lines):
    before = "\n".join(lines)
    after = "\n".join([*lines, "# note"])
    found = comments.comments(Path("m.py"), before, after, source.changed_lines(before, after))
    assert [(violation.rule, violation.anchor) for violation in found] == [("no-comments", "# note")]


@settings(max_examples=200)
@given(lines=st.lists(WORDS, min_size=1, max_size=10), data=st.data())
def test_replacing_line_k_puts_k_in_changed_lines(lines, data):
    k = data.draw(st.integers(min_value=1, max_value=len(lines)))
    before = "\n".join(lines)
    after = "\n".join([*lines[: k - 1], lines[k - 1] + "!", *lines[k:]])
    assert k in source.changed_lines(before, after)
