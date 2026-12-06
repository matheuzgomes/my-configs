from pathlib import Path

from quality_gates import source
from quality_gates.duplicates import Side, _copy, _functions, _in_repository, _side
from tests.test_duplicates import TOTAL, TOTAL_COPY

NESTED = """def outer():
    value = 1
    def inner():
        return value
    return inner
"""
ACCENTED = 'def label():\n    return "café"\n'
LINES = frozenset(range(1, 8))


def put(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_functions_of_a_missing_file_are_empty(tmp_path: Path):
    assert _functions(tmp_path, "missing.py") == []


def test_copy_goes_on_past_a_missing_file(repository: Path, tmp_path: Path):
    put(repository, "src/a.py", TOTAL)
    tree = tmp_path / "tree"
    _copy(repository, ["src/gone.py", "src/a.py"], tree)
    assert (tree / "src/a.py").read_text(encoding="utf-8") == TOTAL


def test_copy_writes_accented_text_as_utf8_bytes(repository: Path, tmp_path: Path):
    put(repository, "src/a.py", ACCENTED)
    tree = tmp_path / "tree"
    _copy(repository, ["src/a.py"], tree)
    assert (tree / "src/a.py").read_bytes() == ACCENTED.encode("utf-8")


def test_side_of_a_file_without_owners_is_none():
    assert _side("missing.py", 1, {}) is None


def test_side_includes_the_last_line_of_a_function():
    owners = {"src/a.py": source.functions(source.parse(TOTAL))}
    end = owners["src/a.py"][0].end
    side = _side("src/a.py", end, owners)
    assert side is not None
    assert side.label == "src/a.py:1 total"


def test_side_is_the_innermost_function_holding_the_line():
    owners = {"src/a.py": source.functions(source.parse(NESTED))}
    side = _side("src/a.py", 4, owners)
    assert side == Side("src/a.py", owners["src/a.py"][1])
    assert side.label == "src/a.py:3 outer.<locals>.inner"


def test_copies_are_found_when_git_lists_no_python_file(repository: Path):
    put(repository, ".gitignore", "*.py\n")
    put(repository, "src/a.py", TOTAL)
    put(repository, "src/b.py", TOTAL_COPY)
    changed = {"src/a.py": LINES, "src/b.py": LINES}
    assert [violation.rule for violation in _in_repository(repository, changed)] == ["duplicate", "duplicate"]


def test_the_pair_cache_is_kept_in_the_plugin_data_folder(repository: Path, plugin_data: Path):
    put(repository, "src/a.py", TOTAL)
    put(repository, "src/b.py", TOTAL_COPY)
    _in_repository(repository, {"src/a.py": LINES, "src/b.py": LINES})
    assert any((plugin_data / "dryer").iterdir())
