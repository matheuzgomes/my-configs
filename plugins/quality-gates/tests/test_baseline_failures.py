import shutil
import sys
from pathlib import Path

import pytest

from quality_gates import baseline, tools
from test_baseline import ADD, BROKEN_CONFTEST, CASE, PASSING, TWO, _commit, _venv

CHECK = baseline.CHECK
CWD_TEST = 'from pathlib import Path\n\n\ndef test_cwd():\n    assert Path.cwd().name == "base"\n'
CWD_CASE = "tests.test_cwd::test_cwd"
VENV_CASE = "venv.tests.test_venv_case::test_add"


@pytest.fixture
def project(repository: Path) -> Path:
    (repository / ".gitignore").write_text(".venv/\n*.log\n", encoding="utf-8")
    _commit(repository, {"calc.py": ADD, "tests/test_calc.py": PASSING, "conftest.py": ""})
    _venv(repository)
    return repository


@pytest.mark.e2e
def test_the_base_runs_in_a_folder_named_base(project: Path):
    _commit(project, {"tests/test_cwd.py": CWD_TEST})
    cache: dict[str, bool] = {}
    assert baseline.old_failures(project, {CWD_CASE}, {}, cache, {}) == set()
    assert cache == {CWD_CASE: False}


def test_a_case_of_a_file_the_base_leaves_out_is_answered_false_in_the_cache(project: Path):
    _commit(project, {"venv/tests/test_venv_case.py": PASSING})
    cache: dict[str, bool] = {}
    assert baseline.old_failures(project, {VENV_CASE}, {}, cache, {}) == set()
    assert cache == {VENV_CASE: False}


@pytest.mark.e2e
def test_a_broken_root_conftest_on_the_base_makes_its_cases_old_failures(project: Path):
    _commit(project, {"conftest.py": BROKEN_CONFTEST})
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) == {CASE}


@pytest.mark.parametrize(("start", "count"), [(None, 1), (1, 2)])
def test_a_base_without_a_venv_counts_one_more_unable_run_and_skips_the_check(project: Path, start: int | None, count: int):
    shutil.rmtree(project / ".venv")
    unable = {} if start is None else {str(project): start}
    tools.clear_skipped()
    assert baseline.old_failures(project, {CASE}, {}, {}, unable) is None
    assert unable == {str(project): count}
    assert tools.skipped() == {CHECK}


def test_a_base_at_the_unable_limit_is_not_run_again(project: Path):
    tools.clear_skipped()
    cache: dict[str, bool] = {}
    unable = {str(project): baseline.MAX_UNABLE}
    assert baseline.old_failures(project, {CASE}, {}, cache, unable) is None
    assert cache == {}
    assert unable == {str(project): baseline.MAX_UNABLE}
    assert tools.skipped() == {CHECK}


@pytest.mark.e2e
def test_run_tests_returns_the_failed_tests_of_the_folder(project: Path, tmp_path: Path):
    _commit(project, {"tests/test_calc.py": TWO})
    result = baseline.run_tests(Path(sys.executable), project, tmp_path / "report.xml", ["tests/test_calc.py"])
    assert result is not None
    assert result.failed == frozenset({"tests.test_calc::test_one", "tests.test_calc::test_two"})


@pytest.mark.e2e
def test_run_tests_gives_no_report_when_the_timeout_is_too_short(project: Path, tmp_path: Path):
    result = baseline.run_tests(Path(sys.executable), project, tmp_path / "report.xml", ["tests/test_calc.py"], timeout=0.001)
    assert result is None
