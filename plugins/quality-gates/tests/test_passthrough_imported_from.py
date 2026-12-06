import ast
from pathlib import Path

import pytest

from quality_gates.passthrough import _imported_from, _last


def test_a_name_that_no_import_brings_in_has_no_files(tmp_path: Path):
    tree = ast.parse("from pkg import other\n")
    assert _imported_from(tmp_path / "test_x.py", tree, "helper") == []


def test_an_absolute_import_maps_the_dotted_module_to_its_files_in_the_root_and_in_src(repository: Path):
    root = repository.resolve()
    tree = ast.parse("from pkg.mod import helper\n")
    found = _imported_from(root / "tests" / "test_x.py", tree, "helper")
    assert found == [
        root / "pkg" / "mod.py",
        root / "pkg" / "mod" / "__init__.py",
        root / "src" / "pkg" / "mod.py",
        root / "src" / "pkg" / "mod" / "__init__.py",
    ]


def test_a_relative_import_is_resolved_from_the_folder_of_the_file(tmp_path: Path):
    base = tmp_path.resolve()
    tree = ast.parse("from .helpers import name\n")
    found = _imported_from(base / "pkg" / "sub" / "mod.py", tree, "name")
    assert found == [base / "pkg" / "sub" / "helpers.py", base / "pkg" / "sub" / "helpers" / "__init__.py"]


def test_a_relative_import_without_a_module_names_the_folder_itself(tmp_path: Path):
    base = tmp_path.resolve()
    tree = ast.parse("from . import name\n")
    found = _imported_from(base / "pkg" / "sub" / "mod.py", tree, "name")
    assert found == [base / "pkg" / "sub.py", base / "pkg" / "sub" / "__init__.py"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [("pkg.sub.Base", "Base"), ("'pkg.sub.Base'", "Base"), ("'pkg.sub.BaseX'", "BaseX")],
)
def test_last_name_is_the_text_after_the_final_dot(source: str, expected: str):
    assert _last(ast.parse(source, mode="eval").body) == expected
