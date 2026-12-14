import subprocess
from pathlib import Path

import pytest

from quality_gates import baseline, reports, suite
from quality_gates.state import MAIN, Session

PYPROJECT = "[project]\nname = 'pkg'\n"
TEST = "def test_one():\n    assert 1\n"
CASE = "tests.test_m::test_one"
REPORT = '<?xml version="1.0" encoding="utf-8"?>\n<testsuites><testsuite name="pytest" tests="1">{case}</testsuite></testsuites>\n'
PASSED = '<testcase classname="tests.test_m" name="test_one"></testcase>'
OTHER_PASSED = '<testcase classname="tests.test_n" name="test_one"></testcase>'
FAILED = '<testcase classname="tests.test_m" name="test_one"><failure message="failed"/></testcase>'


def _project(repository: Path, name: str, module: str = "test_m") -> Path:
    folder = repository / name
    (folder / "tests").mkdir(parents=True)
    (folder / "src").mkdir()
    (folder / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (folder / "tests" / f"{module}.py").write_text(TEST, encoding="utf-8")
    return folder


def _run_in(record: Session, folder: Path, case: str) -> None:
    reports.path_for("").parent.mkdir(parents=True, exist_ok=True)
    reports.path_for("").write_text(REPORT.format(case=case), encoding="utf-8")
    suite.record_run(record, {"cwd": str(folder), "tool_input": {"command": "pytest -q"}})


def test_a_run_is_kept_under_the_project_it_ran_in(repository: Path) -> None:
    first = _project(repository, "first")
    record = Session()
    _run_in(record, first, PASSED)
    assert list(record.tested) == [str(first)]


def test_a_run_in_one_project_leaves_the_last_run_of_another_project_standing(repository: Path) -> None:
    first = _project(repository, "first")
    second = _project(repository, "second", "test_n")
    record = Session()
    record.changed_by(MAIN, [str(first), str(second)])
    _run_in(record, first, FAILED)
    _run_in(record, first, PASSED)
    _run_in(record, second, OTHER_PASSED)
    assert suite.owed(record, MAIN, [first / "src" / "m.py", second / "src" / "m.py"]) == []


def test_a_failure_in_one_project_is_not_settled_by_a_run_of_another(repository: Path) -> None:
    first = _project(repository, "first")
    second = _project(repository, "second", "test_n")
    record = Session()
    record.changed_by(MAIN, [str(first), str(second)])
    _run_in(record, first, FAILED)
    _run_in(record, second, OTHER_PASSED)
    assert [Path(violation.path).is_relative_to(first) for violation in suite.owed(record, MAIN, [first / "src" / "m.py"])] == [True]


def test_a_run_from_the_repository_root_is_kept_under_the_project_of_its_tests(repository: Path) -> None:
    first = _project(repository, "first")
    record = Session()
    _run_in(record, repository, PASSED)
    assert list(record.tested) == [str(first)]


def test_a_run_in_a_sub_project_lists_no_repository_files(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = _project(repository, "first")

    def unlisted(_top: Path) -> frozenset[str]:
        raise AssertionError("the repository files were listed")

    monkeypatch.setattr(baseline, "known", unlisted)
    record = Session()
    _run_in(record, first, PASSED)
    assert list(record.tested) == [str(first)]


def test_a_run_whose_tests_match_no_single_file_stays_under_its_folder(repository: Path) -> None:
    _project(repository, "first")
    _project(repository, "second")
    record = Session()
    _run_in(record, repository, PASSED)
    assert list(record.tested) == [str(repository)]


def test_a_file_of_a_project_folder_is_judged_against_its_head_text(repository: Path) -> None:
    first = _project(repository, "first")
    (first / "src" / "m.py").write_text(TEST, encoding="utf-8")
    git = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "base"], check=True)
    assert suite._before(Session(), first, "src/m.py") == TEST


def test_a_run_from_the_repository_root_counts_for_a_project_below_it(repository: Path) -> None:
    first = _project(repository, "first")
    record = Session()
    record.changed_by(MAIN, [str(first)])
    _run_in(record, repository, PASSED.replace('"tests.test_m"', '"first.tests.test_m"'))
    assert suite.owed(record, MAIN, [first / "src" / "m.py"]) == []
