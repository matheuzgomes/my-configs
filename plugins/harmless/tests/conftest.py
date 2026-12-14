"""Puts the hooks and scripts folders on sys.path so tests import their modules in process, and builds git repositories."""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "hooks"))
sys.path.insert(0, str(PLUGIN / "scripts"))

type Commit = Callable[[dict[str, str | None]], str]


def git(root: Path, *args: str) -> str:
    """Runs git in root and returns its stdout without the trailing newline."""
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    return done.stdout.rstrip("\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """An empty git repository with an identity, so commits work anywhere."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "tests@example.com")
    git(root, "config", "user.name", "Tests")
    git(root, "config", "commit.gpgsign", "false")
    return root


@pytest.fixture
def commit(repo: Path) -> Commit:
    """Writes the files (None deletes one), commits them and returns the commit's 7-character sha."""

    def write(files: dict[str, str | None]) -> str:
        for name, text in files.items():
            path = repo / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "--allow-empty", "-m", "change")
        return git(repo, "rev-parse", "--short=7", "HEAD")

    return write
