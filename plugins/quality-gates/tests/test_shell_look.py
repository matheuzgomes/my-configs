import os
import subprocess
from pathlib import Path

import pytest

from quality_gates import shell, tools
from quality_gates.state import Session


@pytest.fixture(autouse=True)
def fresh_skips() -> None:
    tools.clear_skipped()


def other_repository(root: Path) -> Path:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


def test_changed_lists_each_untracked_python_file_and_no_other_file(repository: Path) -> None:
    (repository / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repository / "notes.txt").write_text("not python\n", encoding="utf-8")
    assert shell._changed(repository) == [repository / "src" / "a.py"]


def test_a_file_name_that_is_not_utf8_is_listed_with_replacement_characters(repository: Path) -> None:
    (repository / os.fsdecode(b"caf\xff.py")).write_text("x = 1\n", encoding="utf-8")
    assert shell._changed(repository) == [repository / "caf�.py"]


def test_a_folder_outside_any_repository_lists_nothing_and_does_not_raise(tmp_path: Path) -> None:
    assert shell._changed(tmp_path) == []


def test_a_failing_status_lists_nothing_even_when_it_printed_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = subprocess.CompletedProcess(args=[], returncode=128, stdout="?? a.py\0", stderr="fatal")
    monkeypatch.setattr(shell.subprocess, "run", lambda *args, **kwargs: failed)
    assert shell._changed(tmp_path) == []


def test_a_folder_at_the_limit_lists_every_file_without_a_skip(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell, "MAX_FILES", 2)
    (repository / "a.py").write_text("a = 1\n", encoding="utf-8")
    (repository / "b.py").write_text("b = 1\n", encoding="utf-8")
    assert shell._changed(repository) == [repository / "a.py", repository / "b.py"]
    assert tools.skipped() == set()


def test_a_folder_over_the_limit_lists_nothing_and_notes_the_skip_with_its_message(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell, "MAX_FILES", 2)
    for name in ("a.py", "b.py", "c.py"):
        (repository / name).write_text("x = 1\n", encoding="utf-8")
    assert shell._changed(repository) == []
    assert tools.skipped() == {f"the shell watch of {repository} (more than 2 changed Python files)"}


def test_look_lists_the_changed_files_of_every_repository_the_session_touched(
    repository: Path, tmp_path: Path
) -> None:
    second = other_repository(tmp_path / "second")
    (repository / "a.py").write_text("a = 1\n", encoding="utf-8")
    (second / "b.py").write_text("b = 1\n", encoding="utf-8")
    record = Session()
    record.originals[str(second / "edited.py")] = ""
    found = shell._look(record, str(repository))
    assert sorted(found) == sorted([repository / "a.py", second / "b.py"])
