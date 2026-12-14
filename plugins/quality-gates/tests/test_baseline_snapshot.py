import subprocess
from pathlib import Path

import pytest

from quality_gates import baseline

GITIGNORE = ".venv/\n__pycache__/\n*.egg-info/\ngen/\n"
CALC = "def add(a, b):\n    return a + b\n"
CALC_EDITED = "def add(a, b):\n    return a - b\n"
DATA = '{"mode": "off"}\n'
DATA_EDITED = '{"mode": "on"}\n'
GONE = "def gone():\n    return 1\n"
TRACKED = {".gitignore", "data.json", "src/calc.py", "src/pkg/inner/gone.py"}
IGNORED_TREE = {
    ".venv/bin/python": "",
    "__pycache__/top.pyc": "",
    "pkg.egg-info/PKG-INFO": "",
    "gen/top.txt": "top",
    "gen/a/b/deep.txt": "deep",
    "gen/__pycache__/m.pyc": "",
    "gen/pkg.egg-info/PKG-INFO": "",
    "gen/buildX/out.txt": "out",
}
IGNORED_KEPT = {"gen/top.txt", "gen/a/b/deep.txt", "gen/buildX/out.txt"}


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


def _files_under(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


@pytest.fixture
def project(repository: Path) -> Path:
    _write(repository, {".gitignore": GITIGNORE, "data.json": DATA, "src/calc.py": CALC, "src/pkg/inner/gone.py": GONE})
    _git(repository, "add", "-A")
    _git(repository, "commit", "-qm", "base")
    return repository


@pytest.mark.parametrize("state", ["missing", "existing"])
def test_snapshot_copies_the_working_files_and_only_the_ignored_files_that_are_not_left_out(project: Path, tmp_path: Path, state: str):
    _write(project, IGNORED_TREE)
    target = tmp_path / "one" / "two" / "snap"
    if state == "existing":
        target.mkdir(parents=True)
    baseline.snapshot(project, target)
    assert _files_under(target) == TRACKED | IGNORED_KEPT


def test_ignored_files_at_the_limit_are_all_copied(project: Path, tmp_path: Path):
    _write(project, {f"gen/f{index}.txt": "" for index in range(baseline.MAX_IGNORED)})
    target = tmp_path / "base"
    baseline.snapshot(project, target)
    assert _files_under(target) == TRACKED | {f"gen/f{index}.txt" for index in range(baseline.MAX_IGNORED)}


def test_one_ignored_file_above_the_limit_raises(project: Path, tmp_path: Path):
    _write(project, {f"gen/f{index}.txt": "" for index in range(baseline.MAX_IGNORED + 1)})
    with pytest.raises(baseline.TooManyIgnoredError):
        baseline.snapshot(project, tmp_path / "base")


@pytest.mark.parametrize(
    ("name", "edited", "expected"),
    [("src/calc.py", CALC_EDITED, CALC_EDITED), ("data.json", DATA_EDITED, DATA)],
    ids=["python-keeps-working-text", "data-comes-from-head"],
)
def test_a_changed_file_keeps_its_working_text_only_when_it_is_python(
    project: Path, tmp_path: Path, name: str, edited: str, expected: str
) -> None:
    _write(project, {name: edited})
    target = tmp_path / "base"
    baseline._populate(project, target, {})
    assert (target / name).read_text(encoding="utf-8") == expected
    assert _files_under(target) == TRACKED


def test_a_tracked_file_deleted_from_disk_is_restored_from_head(project: Path, tmp_path: Path):
    (project / "src/pkg/inner/gone.py").unlink()
    target = tmp_path / "base"
    baseline._populate(project, target, {})
    assert (target / "src/pkg/inner/gone.py").read_text(encoding="utf-8") == GONE
    assert _files_under(target) == TRACKED


def test_the_base_of_a_project_folder_restores_its_files_from_head_by_their_project_paths(repository: Path, tmp_path: Path) -> None:
    _write(repository, {"pkg/data.json": DATA, "pkg/src/gone.py": GONE, "other/data.json": DATA})
    _git(repository, "add", "-A")
    _git(repository, "commit", "-qm", "base")
    _write(repository, {"pkg/data.json": DATA_EDITED})
    (repository / "pkg/src/gone.py").unlink()
    target = tmp_path / "base"
    baseline._populate(repository / "pkg", target, {})
    assert {name: (target / name).read_text(encoding="utf-8") for name in _files_under(target)} == {"data.json": DATA, "src/gone.py": GONE}
