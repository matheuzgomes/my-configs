from pathlib import Path

import pytest

from quality_gates.layers import (
    DEFAULT_SOURCE,
    RULE,
    Declaration,
    _fresh,
    _importlinter,
    _layer_index,
    _outer_index,
    layers,
)
from quality_gates.violation import Violation
from tests.test_layers import LAYERS, declare, edit

DECLARATION = Declaration(("domain", "application", "infrastructure"), "src")
IMPORT = "from infrastructure.db import session\n"
MESSAGE = (
    "infrastructure.db is in the outer layer infrastructure, "
    "and domain code must not import it: depend on an interface the domain layer owns"
)


def test_an_outer_import_reports_the_path_line_rule_message_and_module(repository: Path):
    declare(repository, LAYERS)
    before = "import os\n"
    after = before + IMPORT
    path = edit(repository, "src/domain/order.py", after)
    assert layers(path, before, after, frozenset({2})) == [
        Violation(str(path), 2, RULE, MESSAGE, "infrastructure.db"),
    ]


def test_an_import_already_in_the_file_is_not_flagged_even_on_a_changed_line(repository: Path):
    declare(repository, LAYERS)
    before = "import os\n" + IMPORT
    path = edit(repository, "src/domain/order.py", before)
    assert layers(path, before, before, frozenset({2})) == []


def test_importlinter_takes_only_layers_tables_and_their_layers_reversed():
    layers_table = {"type": "layers", "layers": ["infrastructure", "application", "domain"]}
    forbidden = {"type": "forbidden", "layers": ["a", "b"]}
    pyproject = {"tool": {"importlinter": {"contracts": ["not a table", forbidden, layers_table]}}}
    assert _importlinter(pyproject) == Declaration(("domain", "application", "infrastructure"), DEFAULT_SOURCE)


def test_importlinter_without_a_layers_table_declares_nothing():
    pyproject = {"tool": {"importlinter": {"contracts": ["not a table", {"type": "forbidden", "layers": ["a"]}]}}}
    assert _importlinter(pyproject) is None


def test_importlinter_layers_table_without_layers_is_an_empty_declaration():
    pyproject = {"tool": {"importlinter": {"contracts": [{"type": "layers"}]}}}
    assert _importlinter(pyproject) == Declaration((), DEFAULT_SOURCE)


def test_a_file_needs_the_source_folder_and_a_layer_after_it():
    assert _layer_index(("src",), DECLARATION) is None
    assert _layer_index(("src", "domain"), DECLARATION) == 0
    assert _layer_index(("src", "domain", "order.py"), DECLARATION) == 0


@pytest.mark.parametrize(
    ("name", "index", "expected"),
    [
        pytest.param("domain.order", 0, None, id="test_an_import_into_the_same_layer_is_not_outer"),
        pytest.param("infrastructure.db", 0, 2, id="test_an_import_into_a_further_layer_is_outer"),
    ],
)
def test_an_import_is_outer_only_when_it_reaches_a_further_layer(
    name: str, index: int, expected: int | None
) -> None:
    assert _outer_index(name, index, DECLARATION) == expected


@pytest.mark.parametrize(
    ("previous", "current", "changed"),
    [
        pytest.param(
            [(1, "import os", "os")],
            [(2, "import os", "os")],
            frozenset({2}),
            id="test_a_fresh_import_matched_by_an_earlier_copy_is_not_flagged",
        ),
        pytest.param(
            [(1, "import os", "os")],
            [(1, "import os", "os")],
            frozenset({1}),
            id="test_a_changed_copy_never_consumes_an_earlier_one",
        ),
    ],
)
def test_a_changed_import_matched_by_an_earlier_copy_is_not_flagged(
    previous: list[tuple[int, str, str]], current: list[tuple[int, str, str]], changed: frozenset[int]
) -> None:
    assert _fresh(current, previous, changed) == []


def test_unchanged_copies_consume_the_earlier_copies_before_the_changed_lines():
    previous = [(1, "import os", "os")]
    current = [(1, "import os", "os"), (2, "import os", "os")]
    assert _fresh(current, previous, frozenset({2})) == [(2, "os")]


def test_each_earlier_copy_matches_exactly_one_changed_line():
    previous = [(1, "import os", "os"), (2, "import os", "os")]
    current = [(3, "import os", "os"), (4, "import os", "os"), (5, "import os", "os")]
    assert _fresh(current, previous, frozenset({3, 4, 5})) == [(5, "os")]


def test_a_changed_line_is_flagged_after_an_unrelated_copy_matched():
    previous = [(1, "import os", "os")]
    current = [(2, "import os", "os"), (3, "import sys", "sys")]
    assert _fresh(current, previous, frozenset({2, 3})) == [(3, "sys")]
