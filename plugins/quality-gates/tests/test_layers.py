from pathlib import Path

import pytest

from quality_gates import file_gates, source
from quality_gates.layers import RULE, layers

LAYERS = '[tool.quality-gates]\nlayers = ["domain", "application", "infrastructure"]\n'
IMPORTLINTER = (
    '[[tool.importlinter.contracts]]\nname = "layers"\ntype = "layers"\n'
    'layers = ["infrastructure", "application", "domain"]\n'
)


def declare(repository: Path, text: str) -> None:
    (repository / "pyproject.toml").write_text(text)


def edit(repository: Path, relative: str, text: str) -> Path:
    path = repository / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def found(path: Path, before: str, after: str) -> list[tuple[int, str, str]]:
    violations = layers(path, before, after, source.changed_lines(before, after))
    return [(violation.line, violation.rule, violation.anchor) for violation in violations]


def test_a_new_import_from_an_inner_layer_to_an_outer_one_is_flagged(repository: Path):
    declare(repository, LAYERS)
    before = "import os\n"
    after = "import os\nfrom infrastructure.db import session\n"
    path = edit(repository, "src/domain/order.py", after)
    assert found(path, before, after) == [(2, RULE, "infrastructure.db")]


@pytest.mark.parametrize(
    ("relative", "before", "after"),
    [
        pytest.param(
            "src/infrastructure/db.py",
            "import os\n",
            "import os\nfrom domain.order import Order\n",
            id="test_a_new_import_from_an_outer_layer_to_an_inner_one_is_not_flagged",
        ),
        pytest.param(
            "src/domain/order.py",
            "from infrastructure.db import session\nvalue = 1\n",
            "from infrastructure.db import session\nvalue = 2\n",
            id="test_an_outer_import_already_in_the_file_is_not_flagged_when_other_lines_change",
        ),
    ],
)
def test_an_import_that_is_not_flagged(repository: Path, relative: str, before: str, after: str) -> None:
    declare(repository, LAYERS)
    path = edit(repository, relative, after)
    assert found(path, before, after) == []


def test_a_file_outside_the_source_folder_or_in_no_layer_is_not_flagged(repository: Path):
    declare(repository, LAYERS)
    after = "from infrastructure.db import session\n"
    for relative in ("scripts/seed.py", "src/utils/helpers.py"):
        path = edit(repository, relative, after)
        assert found(path, "", after) == []


def test_without_a_layer_declaration_nothing_is_flagged(repository: Path):
    after = "from infrastructure.db import session\n"
    path = edit(repository, "src/domain/order.py", after)
    assert found(path, "", after) == []
    declare(repository, '[project]\nname = "orders"\n')
    assert found(path, "", after) == []


def test_an_importlinter_layers_contract_answers_like_the_quality_gates_table(repository: Path):
    inner_after = "from infrastructure.db import session\n"
    outer_after = "from domain.order import Order\n"
    inner = edit(repository, "src/domain/order.py", inner_after)
    outer = edit(repository, "src/infrastructure/db.py", outer_after)
    declare(repository, LAYERS)
    table = (found(inner, "", inner_after), found(outer, "", outer_after))
    declare(repository, IMPORTLINTER)
    contract = (found(inner, "", inner_after), found(outer, "", outer_after))
    assert contract == table == ([(1, RULE, "infrastructure.db")], [])


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        pytest.param(
            "from src.infrastructure.db import session\n",
            [(1, RULE, "src.infrastructure.db")],
            id="test_a_src_prefixed_import_is_flagged_as_the_module_written",
        ),
        pytest.param(
            "import os\nimport requests\nimport infrastructure.db as database\n",
            [(3, RULE, "infrastructure.db")],
            id="test_a_plain_import_with_an_alias_is_flagged_and_stdlib_or_third_party_are_not",
        ),
    ],
)
def test_an_outer_import_is_flagged_by_the_module_it_names(
    repository: Path, after: str, expected: list[tuple[int, str, str]]
) -> None:
    declare(repository, LAYERS)
    path = edit(repository, "src/domain/order.py", after)
    assert found(path, "", after) == expected


def test_a_relative_import_is_not_flagged(repository: Path):
    declare(repository, LAYERS)
    after = "from .infrastructure import session\n"
    path = edit(repository, "src/domain/order.py", after)
    assert found(path, "", after) == []


def test_a_custom_source_folder_is_honoured(repository: Path):
    declare(repository, LAYERS + 'source = "app"\n')
    after = "from infrastructure.db import session\n"
    path = edit(repository, "app/domain/order.py", after)
    assert found(path, "", after) == [(1, RULE, "infrastructure.db")]


def test_the_gate_list_reports_a_layer_import(repository: Path):
    declare(repository, LAYERS)
    after = "from infrastructure.db import session\n"
    path = edit(repository, "src/domain/order.py", after)
    assert RULE in [violation.rule for violation in file_gates.check(path, "", after)]
