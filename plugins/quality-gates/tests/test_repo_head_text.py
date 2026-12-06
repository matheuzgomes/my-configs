import subprocess
from pathlib import Path

from quality_gates.repo import head_text

CALC = "def add(a, b):\n    return a + b\n"


def _commit(repo: Path, name: str, content: bytes) -> Path:
    path = repo / name
    path.write_bytes(content)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "base"],
        check=True,
    )
    return path


def test_head_text_is_the_committed_text_as_str(repository: Path):
    path = _commit(repository, "src/calc.py", CALC.encode())
    assert head_text(path) == CALC


def test_bytes_that_are_not_utf8_come_back_with_replacement_characters(repository: Path):
    path = _commit(repository, "src/data.txt", b"a\xffb")
    assert head_text(path) == "a�b"


def test_uncommitted_edits_are_not_in_head(repository: Path):
    path = _commit(repository, "src/calc.py", b"x = 1\n")
    path.write_text("x = 2\n", encoding="utf-8")
    assert head_text(path) == "x = 1\n"


def test_a_file_missing_from_head_is_empty_text(repository: Path):
    _commit(repository, "src/other.py", b"y = 1\n")
    path = repository / "src" / "new.py"
    path.write_text("z = 1\n", encoding="utf-8")
    assert head_text(path) == ""
