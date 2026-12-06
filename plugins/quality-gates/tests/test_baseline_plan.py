import subprocess
from pathlib import Path

import pytest

from quality_gates import baseline

PASSING = "def test_one():\n    assert True\n"


def _git(repo: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "left_out"),
    [
        ("node_modules", True),
        ("node_modules/", True),
        ("src/node_modules/", True),
        ("pkg.egg-info/", True),
        ("src/pkg.egg-info/", True),
        ("build ", False),
        ("buildX", False),
        ("src/app.py", False),
    ],
)
def test_left_out_names_the_ignored_folders_at_any_depth(name: str, *, left_out: bool) -> None:
    assert baseline._left_out(name) is left_out


@pytest.mark.parametrize(
    ("name", "wanted"),
    [
        (".venv/bin/python", False),
        ("venv/x.py", False),
        ("venv/x/y", False),
        ("src/venv/x.py", True),
        ("tests/test_a.py", True),
    ],
)
def test_wanted_drops_only_the_virtualenv_folders_at_the_root(name: str, *, wanted: bool) -> None:
    assert baseline._wanted(name) is wanted


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        pytest.param(["test_calc"], ["test_calc.py"], id="test_candidates_include_the_single_part_module_name"),
        pytest.param(["tests", "test_calc"], ["tests/test_calc.py", "tests.py"], id="test_candidates_go_from_the_longest_path_to_the_shortest"),
    ],
)
def test_candidates_are_the_file_paths_a_module_name_may_stand_for(parts: list[str], expected: list[str]) -> None:
    assert baseline._candidates(parts) == expected


@pytest.mark.parametrize(("count", "expected"), [(40, 40), (41, None)])
def test_a_plan_is_refused_only_above_forty_files(repository: Path, count: int, *, expected: int | None) -> None:
    cases = []
    for index in range(count):
        _write(repository / "tests" / f"test_f{index}.py", PASSING)
        cases.append(f"tests.test_f{index}::test_one")
    plan = baseline._plan(repository, cases)
    assert (None if plan is None else len(plan)) == expected


def test_populate_restores_a_tracked_file_deleted_from_disk(repository: Path, tmp_path: Path) -> None:
    _write(repository / "tests" / "test_calc.py", PASSING)
    _git(repository, "add", "-A")
    _git(repository, "commit", "-qm", "base")
    (repository / "tests" / "test_calc.py").unlink()
    base = tmp_path / "base"
    baseline._populate(repository, base, {})
    assert (base / "tests" / "test_calc.py").read_text(encoding="utf-8") == PASSING


@pytest.mark.parametrize(
    ("with_src", "expected"),
    [(False, ["base"]), (True, ["src", "base"])],
)
def test_roots_are_the_source_folder_when_there_is_one_and_the_base(tmp_path: Path, *, with_src: bool, expected: list[str]) -> None:
    base = tmp_path / "base"
    base.mkdir()
    if with_src:
        (base / "src").mkdir()
    names = [root.name for root in baseline._roots(base)]
    assert names == expected
