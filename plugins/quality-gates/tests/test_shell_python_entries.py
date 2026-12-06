from collections.abc import Callable
from pathlib import Path

import pytest
from test_shell import commit

from quality_gates import shell
from quality_gates.state import Session


@pytest.mark.parametrize("code", ["R", "C"])
def test_a_renamed_or_copied_file_lists_its_new_path_and_skips_its_source(code: str) -> None:
    status = f"{code}  new.py\0old.py\0 M b.py\0"
    assert shell._python_entries(status) == ["new.py", "b.py"]


def test_a_rename_at_the_end_of_the_status_does_not_fail() -> None:
    assert shell._python_entries("R  new.py") == ["new.py"]


def test_only_python_files_are_listed_by_path() -> None:
    assert shell._python_entries(" M a.py\0?? b.txt\0 M c.py\0") == ["a.py", "c.py"]


def test_the_digest_is_the_blake2b_of_the_file_bytes_at_sixteen_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.py"
    path.write_bytes(b"x")
    assert shell._digest(path) == "442a44457137672b3218c1007dc8f76a"


def test_a_file_that_cannot_be_read_has_an_empty_digest(tmp_path: Path) -> None:
    assert shell._digest(tmp_path / "missing.py") == ""


def committed_head(repository: Path) -> Path:
    path = repository / "src" / "a.py"
    path.write_text("head", encoding="utf-8")
    commit(repository)
    return path


@pytest.mark.parametrize(
    ("text", "build"),
    [
        pytest.param(
            "orig",
            lambda path: Session(originals={str(path): "orig"}),
            id="test_a_file_back_to_the_text_the_session_first_saw_is_not_charged",
        ),
        pytest.param(
            "pre",
            lambda path: Session(preexisting={str(path): "pre"}),
            id="test_a_file_never_seen_is_compared_with_its_preexisting_text",
        ),
    ],
)
def test_a_file_at_the_text_already_on_record_is_not_charged(
    repository: Path, text: str, build: Callable[[Path], Session]
) -> None:
    path = committed_head(repository)
    path.write_text(text, encoding="utf-8")
    assert shell._charge(build(path), path, "main") is None


def test_a_file_changed_by_the_session_is_charged_against_its_first_text(repository: Path) -> None:
    path = committed_head(repository)
    path.write_text("new", encoding="utf-8")
    record = Session(originals={str(path): "orig"})
    assert shell._charge(record, path, "main") == (path, "orig", "new")


def test_a_file_never_seen_is_compared_with_its_head_text(repository: Path) -> None:
    path = committed_head(repository)
    path.write_text("new", encoding="utf-8")
    assert shell._charge(Session(), path, "main") == (path, "head", "new")


def test_a_file_that_is_gone_is_not_charged(repository: Path) -> None:
    path = committed_head(repository)
    path.unlink()
    record = Session(originals={str(path): "orig"})
    assert shell._charge(record, path, "main") is None
