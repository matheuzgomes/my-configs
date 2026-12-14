import subprocess
from pathlib import Path

import pytest

from quality_gates import baseline, working_run

GIT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]


def _worktree(repository: Path, tmp_path: Path) -> Path:
    (repository / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    (repository / "pkg").mkdir(exist_ok=True)
    (repository / "pkg" / "pyproject.toml").write_text("[project]\nname = 'pkg'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), *GIT, "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repository), *GIT, "commit", "-qm", "base"], check=True)
    tree = tmp_path / "tree"
    subprocess.run(["git", "-C", str(repository), "worktree", "add", "-q", "-b", "side", str(tree)], check=True)
    return tree


def _venv(folder: Path) -> Path:
    python = folder / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    (folder / ".venv" / "lib" / "python3.14" / "site-packages" / "pytest_cov").mkdir(parents=True)
    return python


@pytest.mark.parametrize("project", ["", "pkg"], ids=["repository-root", "sub-project"])
def test_a_worktree_without_a_virtualenv_uses_the_main_checkouts(repository: Path, tmp_path: Path, project: str) -> None:
    python = _venv(repository / project)
    tree = _worktree(repository, tmp_path)
    assert baseline.interpreter(tree / project) == python
    assert working_run.measures_coverage(tree / project) is True


def test_a_worktree_with_its_own_virtualenv_uses_its_own(repository: Path, tmp_path: Path) -> None:
    _venv(repository)
    tree = _worktree(repository, tmp_path)
    own = _venv(tree)
    assert baseline.interpreter(tree) == own


def test_a_folder_with_its_own_virtualenv_asks_git_nothing(repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree = _worktree(repository, tmp_path)
    own = _venv(tree)

    def no_git(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("git was asked")

    monkeypatch.setattr(baseline.subprocess, "run", no_git)
    assert baseline.interpreter(tree) == own


def test_a_plain_repository_without_a_virtualenv_asks_git_nothing(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("git was asked")

    monkeypatch.setattr(baseline.subprocess, "run", no_git)
    assert baseline.interpreter(repository) is None


def test_a_worktree_whose_main_checkout_has_no_virtualenv_has_none(repository: Path, tmp_path: Path) -> None:
    tree = _worktree(repository, tmp_path)
    assert baseline.interpreter(tree) is None
    assert working_run.measures_coverage(tree) is False
