import os
from pathlib import Path

import pytest

from quality_gates.moves import _deleted_texts, _share, origin
from tests.test_moves import LEGACY, commit, move


def replace_with(repository: Path, deleted: list[str], target: str, text: str) -> Path:
    for name in deleted:
        (repository / name).unlink()
    path = repository / target
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_blank_text_has_an_empty_origin(repository: Path):
    commit(repository, {"src/m.py": LEGACY})
    path = move(repository, "src/m.py", "src/n.py", LEGACY)
    assert origin(path, "\n   \n", {}) == ""


def test_a_deleted_file_sharing_exactly_half_the_lines_is_the_origin(repository: Path):
    commit(repository, {"src/m.py": "a = 1\n"})
    path = move(repository, "src/m.py", "src/n.py", "a = 1\nb = 2\n")
    assert origin(path, "a = 1\nb = 2\n", {}) == "a = 1\n"


@pytest.mark.parametrize(
    ("files", "target", "text"),
    [
        pytest.param(
            {"src/a/m.py": "x = 1\n", "src/b/n.py": "x = 1\ny = 2\n"},
            "src/c/m.py",
            "x = 1\ny = 2\n",
            id="test_the_same_name_wins_over_a_larger_share",
        ),
        pytest.param(
            {"src/a.py": "x = 1\n", "src/b.py": "x = 1\ny = 2\n"},
            "src/new.py",
            "x = 1\n",
            id="test_equally_good_candidates_keep_the_first_one_listed",
        ),
    ],
)
def test_the_best_deleted_file_is_the_origin(repository: Path, files: dict[str, str], target: str, text: str) -> None:
    commit(repository, files)
    path = replace_with(repository, list(files), target, text)
    assert origin(path, text, {}) == "x = 1\n"


def test_share_is_the_fraction_of_lines_found_in_the_text():
    assert _share({"a", "b"}, "a\n") == 0.5


def test_deleted_python_files_map_to_their_head_text(repository: Path):
    commit(repository, {"src/m.py": LEGACY, "src/keep.py": "x = 1\n"})
    (repository / "src/m.py").unlink()
    assert _deleted_texts(repository) == {"src/m.py": LEGACY}


def test_a_deleted_file_name_that_is_not_utf8_is_listed_with_replacement_characters(repository: Path):
    name = os.fsdecode(b"src/\xff.py")
    commit(repository, {name: "x = 1\n"})
    (repository / name).unlink()
    assert _deleted_texts(repository) == {"src/�.py": ""}
