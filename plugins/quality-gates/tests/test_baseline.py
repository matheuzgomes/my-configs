import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from quality_gates import baseline, environment, tools

ADD = "def add(a, b):\n    return a + b\n"
BROKEN_ADD = "def add(a, b):\n    return a - b\n"
PASSING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
FAILING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 4\n"
TWO = "from calc import add\n\n\ndef test_one():\n    assert add(1, 2) == 4\n\n\ndef test_two():\n    assert add(1, 2) == 5\n"
CASE = "tests.test_calc::test_add"
READS_LOCAL_CFG = 'from pathlib import Path\n\nfrom calc import add\n\n\ndef test_add_configured():\n    assert Path("local.cfg").read_text() == "mode=on"\n    assert add(1, 2) == 3\n'
READS_GENERATED = 'from pathlib import Path\n\nfrom calc import add\n\n\ndef test_add_generated():\n    assert Path("generated/values.txt").read_text() == "7"\n    assert add(1, 2) == 3\n'
READS_DATA = 'import json\nfrom pathlib import Path\n\n\ndef test_mode_is_on():\n    assert json.loads(Path("data.json").read_text())["mode"] == "on"\n'
BROKEN_CONFTEST = "import module_that_does_not_exist\n"


def _git(repo: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _commit(repo: Path, files: dict[str, str]) -> None:
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")


def _venv(repo: Path) -> None:
    python = repo / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python.chmod(0o755)


@pytest.fixture
def project(repository: Path) -> Path:
    (repository / ".gitignore").write_text(".venv/\n*.log\n", encoding="utf-8")
    _commit(repository, {"calc.py": ADD, "tests/test_calc.py": PASSING, "conftest.py": ""})
    _venv(repository)
    return repository


def test_a_case_that_fails_now_and_on_the_base_is_an_old_failure(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) == {CASE}


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(_write, id="test_a_case_broken_by_an_uncommitted_source_change_is_not_an_old_failure"),
        pytest.param(_commit, id="test_a_case_broken_by_a_committed_source_change_is_not_an_old_failure"),
    ],
)
def test_a_case_broken_by_a_source_change_is_not_an_old_failure(project: Path, record: Callable[[Path, dict[str, str]], None]):
    originals = {str(project / "calc.py"): ADD}
    record(project, {"calc.py": BROKEN_ADD})
    assert baseline.old_failures(project, {CASE}, originals, {}, {}) == set()


def test_a_case_from_a_test_file_the_session_created_is_not_an_old_failure(project: Path):
    originals = {str(project / "tests" / "test_new.py"): ""}
    _write(project, {"tests/test_new.py": FAILING})
    assert baseline.old_failures(project, {"tests.test_new::test_add"}, originals, {}, {}) == set()


def test_a_case_from_a_test_file_the_session_deleted_is_an_old_failure_when_it_failed_on_the_base(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    originals = {str(project / "tests" / "test_calc.py"): FAILING}
    (project / "tests" / "test_calc.py").unlink()
    assert baseline.old_failures(project, {CASE}, originals, {}, {}) == {CASE}


def test_a_case_whose_file_does_not_collect_on_the_base_is_an_old_failure(project: Path):
    originals = {str(project / "tests" / "test_x.py"): "from calc import missing\n\n\ndef test_y():\n    assert missing == 1\n"}
    _commit(project, {"tests/test_x.py": "from calc import missing\n\n\ndef test_y():\n    assert missing == 1\n"})
    _write(project, {"tests/test_x.py": "from calc import add\n\n\ndef test_y():\n    assert add(1, 2) == 3\n"})
    assert baseline.old_failures(project, {"tests.test_x::test_y"}, originals, {}, {}) == {"tests.test_x::test_y"}


def test_a_case_of_another_file_is_still_answered_when_one_file_does_not_collect_on_the_base(project: Path):
    broken = "from calc import missing\n\n\ndef test_y():\n    assert missing == 1\n"
    originals = {str(project / "tests" / "test_x.py"): broken}
    _commit(project, {"tests/test_x.py": broken, "tests/test_z.py": FAILING})
    _write(project, {"tests/test_x.py": "from calc import add\n\n\ndef test_y():\n    assert add(1, 2) == 3\n"})
    answer = baseline.old_failures(project, {"tests.test_x::test_y", "tests.test_z::test_add"}, originals, {}, {})
    assert answer is not None
    assert {"tests.test_x::test_y", "tests.test_z::test_add"} <= answer


def test_a_file_that_fails_to_collect_now_and_on_the_base_is_an_old_failure(project: Path):
    broken = "from calc import missing\n\n\ndef test_y():\n    assert missing == 1\n"
    _commit(project, {"tests/test_x.py": broken})
    _write(project, {"tests/test_x.py": broken})
    assert baseline.old_failures(project, {"::tests.test_x"}, {}, {}, {}) == {"::tests.test_x"}


def test_a_file_that_collects_on_the_base_and_fails_to_collect_now_is_not_an_old_failure(project: Path):
    _commit(project, {"tests/test_x.py": "def test_y():\n    assert True\n"})
    _write(project, {"tests/test_x.py": "from calc import missing\n\n\ndef test_y():\n    assert missing == 1\n"})
    originals = {str(project / "tests" / "test_x.py"): "def test_y():\n    assert True\n"}
    assert baseline.old_failures(project, {"::tests.test_x"}, originals, {}, {}) == set()


def test_an_empty_init_file_the_session_filled_stays_empty_on_the_base(project: Path):
    _commit(project, {"tests/pkg/__init__.py": "", "tests/pkg/test_thing.py": PASSING})
    originals = {str(project / "tests" / "pkg" / "__init__.py"): ""}
    _write(project, {"tests/pkg/__init__.py": "raise RuntimeError('session broke the import')\n"})
    assert baseline.old_failures(project, {"tests.pkg.test_thing::test_add"}, originals, {}, {}) == set()


def test_the_base_imports_its_own_copy_when_the_live_source_is_on_pythonpath(project: Path, monkeypatch: pytest.MonkeyPatch):
    _git(project, "rm", "-q", "calc.py")
    _commit(project, {"src/calc.py": ADD})
    originals = {str(project / "src" / "calc.py"): ADD}
    _write(project, {"src/calc.py": BROKEN_ADD})
    monkeypatch.setenv("PYTHONPATH", str(project / "src"))
    assert baseline.old_failures(project, {CASE}, originals, {}, {}) == set()


def test_a_stop_at_first_failure_config_does_not_hide_the_other_old_failures(project: Path):
    _commit(project, {"pyproject.toml": '[tool.pytest.ini_options]\naddopts = "-x"\n', "tests/test_two.py": TWO})
    cases = {"tests.test_two::test_one", "tests.test_two::test_two"}
    assert baseline.old_failures(project, cases, {}, {}, {}) == cases


@pytest.mark.parametrize(
    ("committed", "drop_venv"),
    [
        pytest.param(
            {"pyproject.toml": '[tool.pytest.ini_options]\naddopts = "--deselect tests/test_calc.py::test_add"\n', "tests/test_calc.py": FAILING},
            False,
            id="test_a_case_the_base_deselected_is_not_answered",
        ),
        pytest.param({"tests/test_calc.py": FAILING}, True, id="test_without_a_venv_the_base_cannot_run_and_the_check_is_skipped"),
    ],
)
def test_a_base_that_gives_no_answer_skips_the_check(project: Path, committed: dict[str, str], *, drop_venv: bool):
    _commit(project, committed)
    if drop_venv:
        shutil.rmtree(project / ".venv")
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) is None
    assert baseline.CHECK in tools.skipped()


def test_a_case_with_no_test_file_gives_no_answer(project: Path):
    assert baseline.old_failures(project, {"tests.missing::test_x"}, {}, {}, {}) is None


def test_the_answer_comes_from_the_cache_when_the_venv_is_gone(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    cache: dict[str, bool] = {}
    first = baseline.old_failures(project, {CASE}, {}, cache, {})
    shutil.rmtree(project / ".venv")
    second = baseline.old_failures(project, {CASE}, {}, cache, {})
    assert first == {CASE}
    assert second == first


def _script_venv(repo: Path, script: str) -> None:
    python = repo / ".venv" / "bin" / "python"
    python.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")


@pytest.mark.e2e
def test_a_base_that_gives_no_answers_twice_is_not_run_a_third_time(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    _script_venv(project, "exit 3")
    unable: dict[str, int] = {}
    assert baseline.old_failures(project, {CASE}, {}, {}, unable) is None
    assert baseline.old_failures(project, {"tests.test_calc::test_other"}, {}, {}, unable) is None
    assert unable == {str(project): 2}
    marker = project / "base_ran"
    _script_venv(project, f"touch {marker}\nexit 3")
    assert baseline.old_failures(project, {"tests.test_calc::test_third"}, {}, {}, unable) is None
    assert not marker.exists()
    assert baseline.CHECK in tools.skipped()


def test_a_base_run_that_gives_answers_leaves_the_unable_count_empty(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    unable: dict[str, int] = {}
    assert baseline.old_failures(project, {CASE}, {}, {}, unable) == {CASE}
    assert unable == {}


def test_the_base_environment_comes_from_the_event_and_drops_the_pytest_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONLY_IN_PROCESS", "x")
    with environment.use({"K": "v", "PYTEST_ADDOPTS": "-x"}, "/"):
        result = baseline.environment(tmp_path)
    assert result["K"] == "v"
    assert "PYTEST_ADDOPTS" not in result
    assert "PYTHONPATH" in result
    assert "ONLY_IN_PROCESS" not in result


def test_git_runs_with_the_environment_of_the_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_run(command: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        captured.update(options)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(baseline.subprocess, "run", fake_run)
    with environment.use({"K": "v"}, "/"):
        baseline._git(tmp_path, "status")
    assert captured["env"] == {"K": "v"}


@pytest.mark.parametrize(
    ("names", "case", "expected"),
    [
        pytest.param({"tests/unit/test_a.py"}, "tests.unit.test_a::test_ok", "tests/unit/test_a.py", id="test_file_of_finds_the_file_of_a_module_level_case"),
        pytest.param({"tests/unit/test_a.py"}, "tests.unit.test_a.TestThing::test_ok[1]", "tests/unit/test_a.py", id="test_file_of_finds_the_file_of_a_class_level_case"),
        pytest.param({"tests/test_x.py"}, "::tests.test_x", "tests/test_x.py", id="test_file_of_finds_the_file_of_a_collection_error"),
        pytest.param({"backend/tests/test_x.py"}, "tests.test_x::test_y", "backend/tests/test_x.py", id="test_file_of_matches_a_classname_that_starts_below_the_repository_root"),
        pytest.param({"test_calc.py"}, "test_calc", "test_calc.py", id="test_file_of_finds_the_file_of_a_single_part_name"),
        pytest.param({"tests/test_x.py"}, "tests.test_x::test_add[1::9]", "tests/test_x.py", id="test_file_of_keeps_a_parametrize_id_that_holds_double_colons"),
        pytest.param({"sub/tests/test_calc.py"}, "tests.test_calc::test_add", "sub/tests/test_calc.py", id="test_file_of_matches_a_classname_by_its_end"),
    ],
)
def test_file_of_finds_the_file_of_a_case(names: set[str], case: str, expected: str) -> None:
    assert baseline.file_of(names, case) == expected


def test_file_of_is_none_for_an_unknown_module():
    assert baseline.file_of({"tests/unit/test_a.py"}, "tests.unit.test_b::test_ok") is None


def test_file_of_is_none_when_a_classname_suffix_matches_two_files():
    assert baseline.file_of({"backend/tests/test_x.py", "frontend/tests/test_x.py"}, "tests.test_x::test_y") is None


def test_file_of_prefers_the_exact_match_over_a_suffix_match():
    assert baseline.file_of({"tests/test_x.py", "backend/tests/test_x.py"}, "tests.test_x::test_y") == "tests/test_x.py"


def test_known_lists_tracked_untracked_and_deleted_files_but_not_ignored_ones(project: Path):
    _commit(project, {"tracked.py": "", "deleted.py": ""})
    (project / "deleted.py").unlink()
    _write(project, {"new.py": "", "debug.log": ""})
    assert baseline.known(project) == frozenset({".gitignore", "calc.py", "conftest.py", "tests/test_calc.py", "tracked.py", "deleted.py", "new.py"})


@pytest.mark.parametrize(
    ("rule", "committed", "case", "written"),
    [
        pytest.param(
            "local.cfg",
            {"tests/test_cfg.py": READS_LOCAL_CFG},
            "tests.test_cfg::test_add_configured",
            {"local.cfg": "mode=on"},
            id="test_an_ignored_file_the_tests_read_is_copied_to_the_base",
        ),
        pytest.param(
            "generated/",
            {"tests/test_gen.py": READS_GENERATED},
            "tests.test_gen::test_add_generated",
            {"generated/values.txt": "7"},
            id="test_an_ignored_folder_the_tests_read_is_copied_to_the_base",
        ),
    ],
)
def test_an_ignored_path_the_tests_read_is_copied_to_the_base(project: Path, rule: str, committed: dict[str, str], case: str, written: dict[str, str]):
    _commit(project, {".gitignore": f".venv/\n*.log\n{rule}\n", **committed})
    _write(project, written)
    originals = {str(project / "calc.py"): ADD}
    _write(project, {"calc.py": BROKEN_ADD})
    assert baseline.old_failures(project, {case}, originals, {}, {}) == set()


def test_an_ignored_node_modules_file_is_left_out_and_does_not_count_toward_the_limit(project: Path, monkeypatch: pytest.MonkeyPatch):
    _commit(project, {".gitignore": ".venv/\n*.log\nnode_modules/\n"})
    _write(project, {"node_modules/x.txt": "x"})
    monkeypatch.setattr(baseline, "MAX_IGNORED", 0)
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) == set()


def test_more_ignored_files_than_the_limit_leave_the_base_unrun(project: Path, monkeypatch: pytest.MonkeyPatch):
    _commit(project, {".gitignore": ".venv/\n*.log\nlocal.cfg\nother.cfg\n"})
    _write(project, {"local.cfg": "a", "other.cfg": "b"})
    monkeypatch.setattr(baseline, "MAX_IGNORED", 1)
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) is None
    assert baseline.CHECK in tools.skipped()


def test_a_changed_non_python_file_is_copied_from_head_not_from_the_disk(project: Path):
    _commit(project, {"data.json": '{"mode": "on"}', "tests/test_data.py": READS_DATA})
    _write(project, {"data.json": '{"mode": "off"}'})
    assert baseline.old_failures(project, {"tests.test_data::test_mode_is_on"}, {}, {}, {}) == set()


@pytest.mark.e2e
def test_a_case_under_a_root_conftest_that_cannot_load_on_the_base_already_failed_before_the_session(project: Path):
    _commit(project, {"conftest.py": BROKEN_CONFTEST})
    originals = {str(project / "conftest.py"): BROKEN_CONFTEST}
    _write(project, {"conftest.py": ""})
    assert baseline.old_failures(project, {CASE}, originals, {}, {}) == {CASE}
    assert not tools.skipped()


def test_a_broken_base_conftest_with_a_case_outside_its_folder_gives_no_answer(project: Path):
    _commit(project, {"tests/unit/conftest.py": BROKEN_CONFTEST, "tests/unit/test_a.py": PASSING, "tests/other/test_b.py": PASSING})
    originals = {str(project / "tests" / "unit" / "conftest.py"): BROKEN_CONFTEST}
    cases = {"tests.unit.test_a::test_add", "tests.other.test_b::test_add"}
    assert baseline.old_failures(project, cases, originals, {}, {}) is None
    assert baseline.CHECK in tools.skipped()


@pytest.mark.e2e
def test_a_case_in_the_folder_of_a_broken_base_conftest_already_failed_before_the_session(project: Path):
    _commit(project, {"tests/unit/conftest.py": BROKEN_CONFTEST, "tests/unit/test_a.py": PASSING, "tests/other/test_b.py": PASSING})
    originals = {str(project / "tests" / "unit" / "conftest.py"): BROKEN_CONFTEST}
    assert baseline.old_failures(project, {"tests.unit.test_a::test_add"}, originals, {}, {}) == {"tests.unit.test_a::test_add"}


@pytest.mark.e2e
def test_a_base_run_that_leaves_no_report_for_another_reason_gives_no_answer(project: Path):
    python = project / ".venv" / "bin" / "python"
    python.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    assert baseline.old_failures(project, {CASE}, {}, {}, {}) is None
