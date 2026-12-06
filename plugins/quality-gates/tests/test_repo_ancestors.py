import os
import subprocess
from pathlib import Path

import pytest

from quality_gates import repo


def test_ancestors_run_from_the_file_up_to_its_repository_root(tmp_path: Path) -> None:
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    module = root / "pkg" / "module.py"
    module.parent.mkdir()
    module.touch()
    assert list(repo.ancestors(module)) == [root / "pkg", root]


def test_text_reads_the_file_as_utf8(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_bytes("café naïve\n".encode())
    assert repo.text(path) == "café naïve\n"


def test_text_of_a_file_that_is_not_utf8_is_none(tmp_path: Path) -> None:
    path = tmp_path / "binary.txt"
    path.write_bytes(b"\xff\xfe\x00bad")
    assert repo.text(path) is None


def test_read_toml_parses_the_file(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[tool.ruff]\nline-length = 100\n", encoding="utf-8")
    assert repo.read_toml(path) == {"tool": {"ruff": {"line-length": 100}}}


def test_read_toml_of_a_file_that_is_not_utf8_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_bytes(b"\xff[tool]\n")
    assert repo.read_toml(path) == {}


def test_python_files_lists_tracked_and_unignored_python_files(repository: Path) -> None:
    (repository / "src" / "tracked.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "src/tracked.py"], check=True)
    (repository / "src" / "untracked.py").write_text("y = 2\n", encoding="utf-8")
    (repository / "src" / "ignored.py").write_text("z = 3\n", encoding="utf-8")
    (repository / "src" / "notes.txt").write_text("text\n", encoding="utf-8")
    (repository / "XX--XX").touch()
    (repository / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    assert repo.python_files(repository) == ["src/tracked.py", "src/untracked.py"]


def test_python_files_keeps_a_name_that_is_not_utf8_with_a_replacement_character(repository: Path) -> None:
    (repository / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (repository / "src" / os.fsdecode(b"bad\xff.py")).touch()
    assert repo.python_files(repository) == ["src/bad�.py", "src/ok.py"]


def test_python_files_outside_a_repository_is_empty(tmp_path: Path) -> None:
    assert repo.python_files(tmp_path) == []


def test_python_files_ignores_names_when_the_listing_fails(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = subprocess.CompletedProcess(args=[], returncode=1, stdout="src/leftover.py\0", stderr="")
    monkeypatch.setattr(repo.subprocess, "run", lambda *args, **kwargs: failed)
    assert repo.python_files(repository) == []
