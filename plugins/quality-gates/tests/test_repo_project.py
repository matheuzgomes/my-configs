import subprocess
from pathlib import Path

import pytest

from quality_gates import repo

PYPROJECT = "[project]\nname = 'pkg'\n"


def _repository(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


def _folder(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.mark.parametrize("marker", ["pyproject.toml", "setup.cfg", "setup.py", "pytest.ini", "tox.ini"])
def test_the_nearest_folder_with_a_project_file_is_the_project(tmp_path: Path, marker: str) -> None:
    root = _repository(tmp_path / "repo")
    (_folder(root / "plugins" / "pkg") / marker).write_text("", encoding="utf-8")
    assert repo.project(_folder(root / "plugins" / "pkg" / "src" / "deep")) == root / "plugins" / "pkg"


def test_a_project_folder_is_its_own_project(tmp_path: Path) -> None:
    root = _repository(tmp_path / "repo")
    (_folder(root / "pkg") / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert repo.project(root / "pkg") == root / "pkg"


def test_the_inner_project_wins_over_the_repository_one(tmp_path: Path) -> None:
    root = _repository(tmp_path / "repo")
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (_folder(root / "pkg") / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert repo.project(_folder(root / "pkg" / "src")) == root / "pkg"


def test_a_repository_without_a_project_file_is_one_project(tmp_path: Path) -> None:
    root = _repository(tmp_path / "repo")
    assert repo.project(_folder(root / "src" / "deep")) == root


def test_a_project_file_above_the_repository_is_not_its_project(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    root = _repository(tmp_path / "repo")
    assert repo.project(_folder(root / "src")) == root


def test_a_folder_outside_every_repository_has_no_project(tmp_path: Path) -> None:
    folder = _folder(tmp_path / "loose" / "src")
    (tmp_path / "loose" / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert repo.project(folder) is None


def test_a_file_belongs_to_the_project_of_its_folder(tmp_path: Path) -> None:
    root = _repository(tmp_path / "repo")
    (_folder(root / "pkg") / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert repo.project_of(root / "pkg" / "m.py") == root / "pkg"


def test_a_file_outside_every_repository_belongs_to_its_folder(tmp_path: Path) -> None:
    assert repo.project_of(tmp_path / "loose" / "m.py") == tmp_path / "loose"
