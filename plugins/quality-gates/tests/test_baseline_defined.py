from pathlib import Path

import pytest

from quality_gates import baseline
from tests.test_baseline import _commit, _git, _write

ADD = "def add(a, b):\n    return a + b\n"
LATIN_1_TEST = b"text = 'caf\xe9'\n\n\ndef helper():\n    return 1\n\n\ndef test_add():\n    assert helper() == 1\n"


def test_known_includes_a_file_that_is_only_in_head(repository: Path):
    _commit(repository, {"calc.py": ADD, "old.py": "X = 1\n"})
    _git(repository, "rm", "--cached", "-q", "old.py")
    (repository / "old.py").unlink()
    assert baseline.known(repository) == frozenset({"calc.py", "old.py"})


def test_defined_is_false_for_a_file_that_is_not_there(tmp_path: Path):
    assert baseline._defined(tmp_path, "tests/test_x.py", "tests.test_x::test_add") is False


def test_defined_finds_a_function_in_a_file_with_carriage_return_line_endings(tmp_path: Path):
    path = tmp_path / "tests" / "test_x.py"
    path.parent.mkdir()
    path.write_bytes(b"import os\rdef test_add():\r    assert os.sep\r")
    assert baseline._defined(tmp_path, "tests/test_x.py", "tests.test_x::test_add") is True


def test_defined_finds_a_function_named_by_a_parametrize_id_with_double_colons(tmp_path: Path):
    _write(tmp_path, {"tests/test_x.py": "def test_add():\n    assert add(1, 2) == 3\n"})
    assert baseline._defined(tmp_path, "tests/test_x.py", "tests.test_x::test_add[1::9]") is True


@pytest.mark.parametrize(
    ("function", "expected"),
    [("test_add", True), ("helper", True), ("test_missing", False)],
)
def test_defined_reads_a_latin_1_file_and_finds_its_functions(tmp_path: Path, *, function: str, expected: bool):
    path = tmp_path / "tests" / "test_x.py"
    path.parent.mkdir(parents=True)
    path.write_bytes(LATIN_1_TEST)
    assert baseline._defined(tmp_path, "tests/test_x.py", f"tests.test_x::{function}") is expected


def test_put_back_skips_a_path_outside_the_repository_and_writes_the_one_inside(repository: Path, tmp_path: Path):
    base = tmp_path / "base"
    base.mkdir()
    baseline._put_back(repository, base, {str(tmp_path / "outside.py"): "X = 1\n", str(repository / "calc.py"): ADD})
    assert [path.relative_to(base).as_posix() for path in base.rglob("*") if path.is_file()] == ["calc.py"]
    assert (base / "calc.py").read_text(encoding="utf-8") == ADD


def test_put_back_writes_an_untracked_file_with_its_original_text(repository: Path, tmp_path: Path):
    base = tmp_path / "base"
    base.mkdir()
    baseline._put_back(repository, base, {str(repository / "notes.txt"): "hello\n"})
    assert (base / "notes.txt").read_text(encoding="utf-8") == "hello\n"


def test_put_back_removes_a_missing_untracked_file_whose_original_is_empty(repository: Path, tmp_path: Path):
    _commit(repository, {"calc.py": ADD})
    base = tmp_path / "base"
    base.mkdir()
    baseline._put_back(repository, base, {str(repository / "gone.py"): ""})
    assert list(base.iterdir()) == []


def test_put_back_writes_an_empty_original_of_a_file_in_head(repository: Path, tmp_path: Path):
    _commit(repository, {"calc.py": ADD})
    base = tmp_path / "base"
    base.mkdir()
    baseline._put_back(repository, base, {str(repository / "calc.py"): ""})
    assert (base / "calc.py").read_bytes() == b""


def test_put_back_creates_the_folders_of_a_nested_original_that_is_not_on_disk(repository: Path, tmp_path: Path):
    base = tmp_path / "base"
    base.mkdir()
    baseline._put_back(repository, base, {str(repository / "pkg" / "new" / "mod.py"): "X = 1\n"})
    assert (base / "pkg" / "new" / "mod.py").read_text(encoding="utf-8") == "X = 1\n"
