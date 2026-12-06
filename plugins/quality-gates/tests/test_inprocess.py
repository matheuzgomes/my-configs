import os
import subprocess
import sys
from pathlib import Path

from coverage import Coverage

from tests.inprocess import run_pytest


def write_repository(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (root / "tests" / "conftest.py").write_text("import pytest\n\n@pytest.fixture\ndef two():\n    return 2\n", encoding="utf-8")
    (root / "tests" / "test_calc.py").write_text("from calc import add\n\ndef test_add(two):\n    assert add(1, 1) == two\n\ndef test_bad(two):\n    assert add(1, 2) == two\n", encoding="utf-8")


def test_an_inprocess_run_matches_a_subprocess_run(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write_repository(root)
    env = os.environ | {"PYTHONPATH": str(root / "src")}
    report = tmp_path / "report.xml"
    inside = run_pytest(["-q", f"--junitxml={report}"], root, env)
    outside = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=root, env=env, capture_output=True, text=True, check=False)
    assert (inside.returncode, "1 failed, 1 passed" in inside.stdout) == (outside.returncode, "1 failed, 1 passed" in outside.stdout)
    assert 'tests="2"' in report.read_text(encoding="utf-8")


def test_an_inprocess_run_leaves_the_outer_process_as_it_was(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write_repository(root)
    before = (os.getcwd(), list(sys.path), set(sys.modules), dict(os.environ), list(sys.meta_path))
    run_pytest(["-q"], root, os.environ | {"PYTHONPATH": str(root / "src"), "EXTRA": "1"})
    assert (os.getcwd(), list(sys.path), set(sys.modules), dict(os.environ), list(sys.meta_path)) == before


def test_two_runs_of_repositories_with_the_same_module_names_see_their_own_code(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    write_repository(first)
    write_repository(second)
    (second / "src" / "calc.py").write_text("def add(a, b):\n    return 2\n", encoding="utf-8")
    codes = [run_pytest(["-q"], root, os.environ | {"PYTHONPATH": str(root / "src")}).returncode for root in (first, second)]
    assert codes == [1, 0]


def test_a_covered_run_that_fails_collection_leaves_no_coverage_collector_running(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --cov=. --cov-report=\n", encoding="utf-8")
    (tmp_path / "test_broken.py").write_text("import module_that_does_not_exist\n", encoding="utf-8")
    measuring = Coverage.current()
    run_pytest(["-q", "test_broken.py"], tmp_path)
    assert Coverage.current() is measuring
