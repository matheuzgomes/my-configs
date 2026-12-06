from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.comments import COMMENT_RULE, STRING_MESSAGE, _fresh, _lines_in_new_scope, comments
from quality_gates.violation import Violation

NESTED = "def outer():\n    def inner():\n        return 1\n    return inner\n"


def test_a_new_bare_string_is_reported_with_its_path_line_rule_message_and_text():
    found = comments(Path("module.py"), "x = 1\n", 'x = 1\n"lit"\n', frozenset({2}))

    assert found == [Violation("module.py", 2, COMMENT_RULE, STRING_MESSAGE, "'lit'")]


def test_a_bare_string_already_in_the_original_is_not_reported():
    before = 'x = 1\n"note"\n'
    after = 'x = 1\n"note"\ny = 2\n'

    assert comments(Path("module.py"), before, after, frozenset({2})) == []


@pytest.mark.parametrize(
    ("current", "previous", "changed", "new_scope", "expected"),
    [
        pytest.param(
            [(1, "x"), (2, "a")], [], frozenset({2}), frozenset(), [(2, "a")], id="unchanged lines are skipped"
        ),
        pytest.param(
            [(2, "a"), (3, "a")],
            [(1, "a")],
            frozenset({2, 3}),
            frozenset(),
            [(3, "a")],
            id="one previous occurrence absorbs one repeat",
        ),
        pytest.param(
            [(1, "a"), (2, "a")],
            [(1, "a")],
            frozenset({2}),
            frozenset(),
            [(2, "a")],
            id="an unchanged line uses up the previous occurrence",
        ),
        pytest.param(
            [(2, "a")], [(1, "a")], frozenset({2}), frozenset({2}), [(2, "a")], id="a line in a new scope is kept"
        ),
    ],
)
def test_fresh_keeps_the_changed_items_the_previous_pool_does_not_absorb(
    current: list[tuple[int, str]],
    previous: list[tuple[int, str]],
    changed: frozenset[int],
    new_scope: frozenset[int],
    expected: list[tuple[int, str]],
):
    assert _fresh(current, previous, changed, new_scope) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        pytest.param("", NESTED, frozenset({1, 2, 3, 4}), id="everything is new against an empty original"),
        pytest.param(
            "def outer():\n    return 0\n", NESTED, frozenset({2, 3}), id="only the nested scope is new"
        ),
        pytest.param("def outer(:\n", NESTED, frozenset(), id="an unparsable original gives no new scope"),
    ],
)
def test_lines_in_new_scope_name_the_innermost_scope_that_the_original_lacks(
    before: str, after: str, expected: frozenset[int]
):
    assert _lines_in_new_scope(source.parse(before), source.parse(after)) == expected
