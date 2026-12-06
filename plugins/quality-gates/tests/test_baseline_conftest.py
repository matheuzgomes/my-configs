from pathlib import Path

import pytest

from quality_gates import baseline
from tests.test_baseline import BROKEN_CONFTEST


def _broken_stderr(base: Path, relative: str) -> str:
    path = base / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BROKEN_CONFTEST, encoding="utf-8")
    return f"ImportError while loading conftest '{path}'.\n"


@pytest.mark.parametrize(
    ("relative", "folder"),
    [("conftest.py", ""), ("tests/conftest.py", "tests"), ("tests/unit/conftest.py", "tests/unit")],
)
def test_a_broken_conftest_names_its_folder_relative_to_the_base(tmp_path: Path, relative: str, folder: str):
    base = tmp_path / "base"
    base.mkdir()
    assert baseline._broken_folder(_broken_stderr(base, relative), base) == folder


def test_a_broken_conftest_outside_the_base_names_no_folder(tmp_path: Path):
    base = tmp_path / "base"
    base.mkdir()
    stderr = f"ImportError while loading conftest '{tmp_path / 'outside' / 'conftest.py'}'.\n"
    assert baseline._broken_folder(stderr, base) is None


def test_stderr_without_a_broken_conftest_names_no_folder(tmp_path: Path):
    assert baseline._broken_folder("collected 1 item\n", tmp_path) is None


@pytest.mark.parametrize(
    ("relative", "plan"),
    [
        ("conftest.py", {"test_a.py::test_one": "test_a.py", "tests/test_b.py::test_two": "tests/test_b.py"}),
        ("tests/conftest.py", {"tests/test_b.py::test_two": "tests/test_b.py"}),
        ("tests/unit/conftest.py", {"tests/unit/test_c.py::test_three": "tests/unit/test_c.py"}),
    ],
)
def test_a_case_inside_the_folder_of_a_broken_conftest_is_found(tmp_path: Path, relative: str, plan: dict[str, str]):
    base = tmp_path / "base"
    base.mkdir()
    stderr = _broken_stderr(base, relative)
    assert baseline._unloaded_conftest(stderr, base, list(plan), plan) == dict.fromkeys(plan, True)


@pytest.mark.parametrize(
    ("relative", "plan"),
    [
        ("tests/conftest.py", {"test_a.py::test_one": "test_a.py"}),
        ("tests/unit/conftest.py", {"tests/unit/test_c.py::test_three": "tests/unit/test_c.py", "tests/test_b.py::test_two": "tests/test_b.py"}),
    ],
)
def test_a_case_outside_the_folder_of_a_broken_conftest_gives_no_answer(tmp_path: Path, relative: str, plan: dict[str, str]):
    base = tmp_path / "base"
    base.mkdir()
    stderr = _broken_stderr(base, relative)
    assert baseline._unloaded_conftest(stderr, base, list(plan), plan) is None


def test_stderr_without_a_broken_conftest_gives_no_answer(tmp_path: Path):
    plan = {"test_a.py::test_one": "test_a.py"}
    assert baseline._unloaded_conftest("collected 1 item\n", tmp_path, list(plan), plan) is None
