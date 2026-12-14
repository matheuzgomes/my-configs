import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from quality_gates import baseline, environment, repo, reports, suite, tools
from quality_gates.state import MAIN, Session
from quality_gates.violation import Violation
from tests.inprocess import run_pytest

SESSION = "s1"
ADD = "def add(a, b):\n    return a + b\n"
BROKEN_ADD = "def add(a, b):\n    return a - b\n"
PASSING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
FAILING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 4\n"
OTHER = "def test_other():\n    assert 'ok'.upper() == 'OK'\n"
MANY = "import pytest\n\nfrom calc import add\n\n\n@pytest.mark.parametrize('n', range(25))\ndef test_adds_one(n):\n    assert add(n, 1) == n + 1\n"
CASE = "tests.test_calc::test_add"
PARAM_ONE = "import pytest\n\nfrom calc import add\n\n\n@pytest.mark.parametrize('n', [1])\ndef test_adds_one(n):\n    assert add(n, 1) == n + 1\n"
PARAM_ZERO = "import pytest\n\nfrom calc import add\n\n\n@pytest.mark.parametrize('n', [0])\ndef test_adds_one(n):\n    assert add(n, 0) == n\n"
SKIPPED_TEST = "import pytest\n\nfrom calc import add\n\n\n@pytest.mark.skip(reason='not now')\ndef test_add():\n    assert add(1, 2) == 3\n"
SWAPPED_ADD = "def add(a, b):\n    return b + a\n"
PARAM_ADD = "import pytest\n\nfrom calc import add\n\n\n@pytest.mark.parametrize('n', [1, 2])\ndef test_add(n):\n    assert add(n, 1) == n + 1\n"
RENAMED = "from calc import add\n\n\ndef test_sum():\n    assert add(1, 2) == 3\n"
INTERNAL_REPORT = '<?xml version="1.0" encoding="utf-8"?>\n<testsuites><testsuite name="pytest" tests="2">\n<testcase classname="tests.test_calc" name="test_add"/>\n<testcase classname="pytest" name="internal"><error message="internal error"/></testcase>\n</testsuite></testsuites>\n'


def run(command: str, stdout: str = "", error: str | None = None, cwd: str = "") -> dict:
    payload: dict = {"cwd": cwd, "tool_input": {"command": command}, "tool_response": {"stdout": stdout, "stderr": ""}}
    if error is not None:
        payload = {"cwd": cwd, "tool_input": {"command": command}, "error": error, "hook_event_name": "PostToolUseFailure"}
    return payload


def test_run_key_resolves_a_cd_from_the_event_cwd(repository: Path) -> None:
    (repository / "sub").mkdir()
    payload: dict[str, object] = {"tool_input": {"command": "cd sub && pytest"}}
    with environment.use({}, str(repository)):
        assert suite._run_key(payload) == str(repository)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (run("uv run pytest -q", "12 passed in 0.31s"), True),
        (run("python -m pytest tests/test_m.py::test_one", "1 passed, 3 deselected in 0.1s"), True),
        (run("pytest -q | tail -1", "1 failed, 11 passed in 0.4s"), False),
        (run("pytest -q || true", "FAILED tests/test_m.py::test_one - assert 1 == 2\n1 failed in 0.1s"), False),
        (run("pytest", error="Error: Exit code 1\n2 errors in 0.2s"), False),
        (run("python -m unittest", "...\n----\nRan 3 tests in 0.001s\n\nOK"), True),
        (run("python -m unittest", "Ran 3 tests in 0.001s\n\nFAILED (failures=1)"), False),
        (run("make test", "8 passed in 1.0s"), True),
        (run("make check", "0 errors, 0 warnings, 0 informations \n==== 5 passed in 0.1s ===="), True),
        (run("make check", "2 errors, 0 warnings, 0 informations \n==== 5 passed in 0.1s ===="), False),
        (run("uv add --dev pytest", "Resolved 12 packages"), None),
        (run("cat last-run.log", "12 passed in 0.31s"), None),
        (run("pytest --collect-only -q", "12 tests collected in 0.1s"), None),
    ],
)
def test_a_run_counts_by_its_summary(payload: dict, *, expected: bool | None):
    assert suite.outcome(payload) == expected


def test_a_large_output_is_read_from_the_persisted_file(tmp_path: Path):
    log = tmp_path / "output.txt"
    log.write_text("x\n" * 50_000 + "3 failed, 9 passed in 2.0s\n", encoding="utf-8")
    payload = {"tool_input": {"command": "pytest"}, "tool_response": {"stdout": "x\n", "persistedOutputPath": str(log)}}
    assert suite.outcome(payload) is False


def with_tests(repository: Path) -> Path:
    (repository / "tests").mkdir(exist_ok=True)
    (repository / "tests" / "test_m.py").write_text("def test_one():\n    assert 1\n", encoding="utf-8")
    return repository / "src" / "m.py"


def rules(record: Session, agent: str, changed: list[Path]) -> list[str]:
    return [violation.message for violation in suite.owed(record, agent, changed)]


def test_a_change_with_no_run_after_it_owes_a_green_run(repository: Path):
    record = Session()
    record.changed_by(MAIN)
    assert rules(record, MAIN, [with_tests(repository)]) == [suite.MISSING]


@pytest.mark.parametrize(
    "outside",
    [
        pytest.param(False, id="test_a_green_run_after_the_last_change_settles_it"),
        pytest.param(True, id="test_a_run_outside_every_repository_counts_for_each_repository"),
    ],
)
def test_a_green_run_settles_the_change_in_or_outside_its_repository(repository: Path, tmp_path: Path, *, outside: bool):
    record = Session()
    record.changed_by(MAIN)
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(tmp_path if outside else repository)))
    assert rules(record, MAIN, [with_tests(repository)]) == []


def test_a_change_after_the_green_run_owes_another(repository: Path):
    record = Session()
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    record.changed_by("a1")
    assert rules(record, MAIN, [with_tests(repository)]) == [suite.MISSING]
    assert rules(record, "a2", [with_tests(repository)]) == []


def test_a_failing_last_run_owes_a_passing_one(repository: Path):
    record = Session()
    record.changed_by(MAIN)
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    suite.record_run(record, run("pytest -q", "1 failed, 2 passed in 0.1s", cwd=str(repository)))
    assert rules(record, MAIN, [with_tests(repository)]) == [suite.FAILING]


def test_a_repository_without_tests_owes_nothing(repository: Path):
    record = Session()
    record.changed_by(MAIN)
    assert rules(record, MAIN, [repository / "src" / "m.py"]) == []


def test_a_green_run_in_each_repository_settles_its_own_changes(repository: Path, tmp_path: Path):
    second = _second(tmp_path, {"tests/test_second.py": OTHER})
    record = Session()
    record.changed_by(MAIN)
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(second)))
    assert suite.owed(record, MAIN, [with_tests(repository), second / "calc.py"]) == []


def test_a_green_run_stays_settled_when_a_later_edit_lands_in_another_repository(repository: Path, tmp_path: Path):
    second = _second(tmp_path, {"tests/test_second.py": OTHER})
    with_tests(repository)
    record = Session()
    mine = _edit(record, repository, "src/m.py", ADD)
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    other = _edit(record, second, "calc.py", SWAPPED_ADD)
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(second)))
    assert suite.owed(record, MAIN, [mine, other]) == []


def test_a_subagent_green_run_stays_settled_when_the_main_thread_edits_another_repository(repository: Path, tmp_path: Path):
    second = _second(tmp_path, {})
    mine = with_tests(repository)
    record = Session()
    record.changed_by("a1", [str(repository)])
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    record.changed_by(MAIN, [str(second)])
    assert rules(record, "a1", [mine]) == []


def test_a_failing_run_in_one_repository_owes_only_that_repository(repository: Path, tmp_path: Path):
    second = _second(tmp_path, {"tests/test_second.py": OTHER})
    record = Session()
    record.changed_by(MAIN)
    suite.record_run(record, run("pytest -q", "1 failed, 2 passed in 0.1s", cwd=str(repository)))
    suite.record_run(record, run("pytest -q", "3 passed in 0.1s", cwd=str(second)))
    assert suite.owed(record, MAIN, [with_tests(repository), second / "calc.py"]) == [
        Violation(str(repository), 1, suite.RULE, suite.FAILING, "change 1"),
    ]


def test_a_run_that_changes_directory_is_kept_under_the_repository_it_entered(repository: Path, tmp_path: Path):
    second = _second(tmp_path, {})
    record = Session()
    suite.record_run(record, run(f"cd {second} && pytest -q", "3 passed in 0.1s", cwd=str(repository)))
    assert record.tested == {str(second): {"at": 1, "green": True, "stamp": None}}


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
    (repository / ".gitignore").write_text(".venv/\n__pycache__/\n*.log\n", encoding="utf-8")
    _commit(repository, {"calc.py": ADD, "tests/test_calc.py": PASSING, "conftest.py": ""})
    _venv(repository)
    return repository


def _second(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "second"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _commit(root, {".gitignore": ".venv/\n__pycache__/\n", "calc.py": ADD, "conftest.py": "", **files})
    _venv(root)
    return root


def _edit(record: Session, repository: Path, name: str, text: str) -> Path:
    path = repository / name
    record.originals.setdefault(str(path), path.read_text(encoding="utf-8") if path.exists() else "")
    _write(repository, {name: text})
    record.changed_by(MAIN, [str(repo.root(path))])
    return path


def _pytest_run(record: Session, repository: Path, *arguments: str, folder: Path | None = None, anywhere: bool = False, process: bool = False) -> None:
    report = reports.path_for(SESSION)
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest_arguments = ["-q", "-p", "no:cacheprovider", f"--junitxml={report}", *arguments]
    if process:
        subprocess.run([sys.executable, "-m", "pytest", *pytest_arguments], cwd=folder or repository, capture_output=True, check=False)
    else:
        run_pytest(pytest_arguments, folder or repository)
    payload: dict = {"session_id": SESSION, "tool_input": {"command": "pytest -q"}, "tool_response": {"stdout": "", "stderr": ""}}
    if not anywhere:
        payload["cwd"] = str(folder or repository)
    suite.record_run(record, payload)


def _owed(record: Session, agent: str, changed: list[Path]) -> list[Violation]:
    return suite.owed(record, agent, changed, SESSION)


@pytest.mark.parametrize(
    "process",
    [
        pytest.param(False, id="test_a_green_report_after_the_last_change_owes_nothing"),
        pytest.param(True, id="test_a_green_report_after_the_last_change_owes_nothing_through_the_process", marks=pytest.mark.e2e),
    ],
)
def test_a_green_report_after_the_last_change_owes_nothing(project: Path, *, process: bool):
    record = Session()
    record.changed_by(MAIN)
    _pytest_run(record, project, "tests/test_calc.py", process=process)
    assert _owed(record, MAIN, [project / "calc.py"]) == []


def test_a_failing_case_that_also_fails_on_the_base_owes_nothing(project: Path):
    _commit(project, {"tests/test_calc.py": FAILING})
    record = Session()
    record.changed_by(MAIN)
    record.originals[str(project / "calc.py")] = ADD
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [project / "calc.py"]) == []


def test_a_failing_test_the_session_added_owes_the_added_message(project: Path):
    record = Session()
    test_file = _edit(record, project, "tests/test_new.py", FAILING)
    _pytest_run(record, project, "tests/test_new.py")
    assert _owed(record, MAIN, [test_file]) == [
        Violation(str(project / "tests" / "test_new.py"), 1, suite.ADDED_RULE, suite.ADDED.format(name="test_add"), "tests.test_new::test_add"),
    ]


def test_only_a_test_that_passed_before_the_session_is_a_hard_rule_when_it_fails():
    assert suite.ADDED_RULE not in suite.HARD
    assert suite.NEW_RULE in suite.HARD


def test_a_case_the_session_broke_owes_a_new_failure(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NEW_RULE, suite.NEW.format(name="test_add"), CASE),
    ]


@pytest.mark.parametrize("anywhere", [False, True], ids=["in-the-repository", "outside-every-repository"])
def test_a_failing_case_the_last_run_left_out_owes_a_rerun(project: Path, *, anywhere: bool):
    record = Session()
    record.checked = {"unable": suite.MAX_UNABLE}
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py", anywhere=anywhere)
    _write(project, {"tests/test_other.py": OTHER})
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NOT_RUN_RULE, suite.NOT_RERUN.format(name="test_add"), CASE),
    ]


@pytest.mark.parametrize(
    "edited",
    [
        pytest.param(False, id="test_a_failing_case_whose_test_file_is_gone_owes_a_removal"),
        pytest.param(True, id="test_a_head_file_the_session_edited_then_deleted_after_it_failed_owes_a_removal"),
    ],
)
def test_a_failing_case_whose_test_file_is_gone_owes_a_removal(project: Path, *, edited: bool):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    if edited:
        _edit(record, project, "tests/test_calc.py", OTHER)
    (project / "tests" / "test_calc.py").unlink()
    _write(project, {"tests/test_other.py": OTHER})
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.REMOVED_RULE, suite.REMOVED.format(name="test_add"), CASE),
    ]


def test_a_changed_test_file_the_last_run_skipped_owes_a_run(project: Path):
    record = Session()
    record.checked = {"unable": suite.MAX_UNABLE}
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [added]) == [
        Violation(str(added), 1, suite.RULE, suite.UNRUN, "tests.test_other"),
    ]


@pytest.mark.parametrize(
    "edited_after_release",
    [pytest.param(False, id="released"), pytest.param(True, id="edited_after_release")],
)
def test_a_released_change_owes_no_run_of_its_test_files(project: Path, *, edited_after_release: bool):
    record = Session()
    record.checked = {"unable": suite.MAX_UNABLE}
    added = _edit(record, project, "tests/test_other.py", OTHER)
    record.released.append(Violation(str(project), 1, suite.RULE, suite.MISSING, suite._debt_anchor(record.edited[MAIN])).key)
    if edited_after_release:
        _edit(record, project, "tests/test_other.py", OTHER + "\n")
    _pytest_run(record, project, "tests/test_calc.py")
    expected = [Violation(str(added), 1, suite.RULE, suite.UNRUN, "tests.test_other")] if edited_after_release else []
    assert _owed(record, MAIN, [added]) == expected


def test_a_changed_test_file_that_a_later_run_covered_owes_nothing(project: Path):
    record = Session()
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "tests/test_calc.py")
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [added]) == []


def test_without_a_venv_a_red_report_owes_the_failing_rule_and_skips_the_base(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    shutil.rmtree(project / ".venv")
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc]) == [Violation(str(project), 1, suite.RULE, suite.FAILING, "change 1")]
    assert baseline.CHECK in tools.skipped()


def test_a_pytest_internal_error_owes_the_internal_text_and_never_asks_the_base(repository: Path):
    (repository / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    _commit(repository, {"calc.py": ADD, "tests/test_calc.py": PASSING})
    calc = repository / "calc.py"
    record = Session()
    record.changed_by(MAIN)
    report = reports.path_for(SESSION)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(INTERNAL_REPORT, encoding="utf-8")
    reports.keep(SESSION, str(repository))
    stamp = reports.read(report)
    record.tested = {str(repository): {"at": record.clock + 1, "green": False, "stamp": stamp.stamp, "failed": sorted(stamp.failed)}}
    assert _owed(record, MAIN, [calc]) == [Violation(str(repository), 1, suite.RULE, suite.INTERNAL, "change 1")]
    assert tools.skipped() == set()


def test_a_collect_only_run_does_not_count_as_a_run(project: Path):
    record = Session()
    record.checked = {"unable": suite.MAX_UNABLE}
    record.changed_by(MAIN)
    _pytest_run(record, project, "--collect-only")
    assert [violation.message for violation in _owed(record, MAIN, [project / "calc.py"])] == [suite.MISSING]


def test_a_summary_only_run_after_a_report_run_leaves_no_failed_list(project: Path):
    record = Session()
    record.changed_by(MAIN)
    _pytest_run(record, project, "tests/test_calc.py")
    suite.record_run(record, {"session_id": SESSION, "cwd": str(project), "tool_input": {"command": "pytest -q"}, "tool_response": {"stdout": "1 passed in 0.1s", "stderr": ""}})
    assert record.tested[str(project)]["green"] is True
    assert "failed" not in record.tested[str(project)]


def test_failures_seen_before_the_first_change_are_not_kept(project: Path):
    _write(project, {"tests/test_calc.py": FAILING})
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    assert record.failures == {}


def test_failures_seen_after_the_first_change_are_kept_under_their_repository(project: Path):
    record = Session()
    _edit(record, project, "tests/test_calc.py", FAILING)
    _pytest_run(record, project, "tests/test_calc.py")
    assert record.failures == {str(project): [CASE]}


def test_more_than_listed_new_failures_end_with_the_more_violation(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _write(project, {"tests/test_many.py": MANY})
    _pytest_run(record, project, "tests/test_many.py")
    found = _owed(record, MAIN, [calc])
    assert len(found) == suite.LISTED + 1
    assert found[-1].message == "and 5 more tests fail or were not run, in tests/test_many.py"


def test_a_failing_test_turned_parametrized_is_settled_by_its_cases(project: Path):
    record = Session()
    _edit(record, project, "tests/test_calc.py", FAILING)
    _pytest_run(record, project, "tests/test_calc.py")
    test = _edit(record, project, "tests/test_calc.py", PARAM_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    assert record.failures == {str(project): [CASE]}
    assert _owed(record, MAIN, [test]) == []


def test_a_parametrized_case_whose_parameters_changed_owes_a_removal(project: Path):
    _commit(project, {"tests/test_param.py": PARAM_ONE})
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _edit(record, project, "tests/test_param.py", PARAM_ONE)
    _pytest_run(record, project, "tests/test_param.py")
    _edit(record, project, "tests/test_param.py", PARAM_ZERO)
    _pytest_run(record, project, "tests/test_param.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_param.py"), 1, suite.REMOVED_RULE, suite.REMOVED.format(name="test_adds_one[1]"), "tests.test_param::test_adds_one[1]"),
    ]


def test_a_failing_case_the_last_run_skipped_owes_a_removal_with_the_skipped_text(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    test = _edit(record, project, "tests/test_calc.py", SKIPPED_TEST)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc, test]) == [
        Violation(str(test), 1, suite.REMOVED_RULE, suite.SKIPPED.format(name="test_add"), CASE),
    ]


def test_a_changed_test_file_whose_tests_were_all_skipped_owes_nothing(project: Path):
    record = Session()
    test = _edit(record, project, "tests/test_calc.py", SKIPPED_TEST)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [test]) == []


def test_a_changed_test_file_run_from_a_subfolder_owes_nothing(project: Path):
    record = Session()
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "test_other.py", folder=project / "tests")
    assert _owed(record, MAIN, [added]) == []


def test_a_test_the_session_wrote_and_renamed_after_it_failed_owes_nothing(project: Path):
    record = Session()
    test = _edit(record, project, "tests/test_new.py", FAILING)
    _pytest_run(record, project, "tests/test_new.py")
    _edit(record, project, "tests/test_new.py", RENAMED)
    _pytest_run(record, project, "tests/test_new.py")
    assert _owed(record, MAIN, [test]) == []


def test_a_head_function_the_session_deleted_after_it_failed_owes_a_removal(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    _write(project, {"tests/test_calc.py": OTHER})
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.REMOVED_RULE, suite.REMOVED.format(name="test_add"), CASE),
    ]


def test_an_earlier_failure_the_last_run_did_not_run_is_owed_on_its_case_and_keeps_its_key_while_the_base_cannot_run(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    shutil.rmtree(project / ".venv")
    _write(project, {"tests/test_other.py": OTHER})
    _pytest_run(record, project, "tests/test_other.py")
    first = _owed(record, MAIN, [calc])
    _edit(record, project, "tests/test_extra.py", OTHER)
    _pytest_run(record, project, "tests/test_other.py")
    assert first == _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NOT_RUN_RULE, suite.NOT_RERUN.format(name="test_add"), CASE),
    ]


def test_an_earlier_failure_beside_a_failing_last_run_while_the_base_cannot_run_owes_the_failing_run(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    shutil.rmtree(project / ".venv")
    _write(project, {"tests/test_other.py": FAILING})
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project), 1, suite.RULE, suite.FAILING, "change 1"),
    ]


def _agent_edit(record: Session, repository: Path, name: str, text: str, agent: str) -> Path:
    path = _edit(record, repository, name, text)
    record.remember(str(path), record.originals[str(path)], agent)
    record.changed_by(agent, [str(repo.root(path))])
    return path


@pytest.mark.parametrize(
    ("name", "text", "charged"),
    [
        pytest.param("calc.py", ADD, False, id="test_a_subagent_is_not_charged_with_an_earlier_failure_in_a_file_it_did_not_edit"),
        pytest.param("tests/test_calc.py", PASSING, True, id="test_a_subagent_is_charged_with_an_earlier_failure_in_a_file_it_edited"),
    ],
)
def test_a_subagent_is_charged_only_for_the_earlier_failures_in_its_own_files(project: Path, *, name: str, text: str, charged: bool):
    record = Session()
    _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    shutil.rmtree(project / ".venv")
    _agent_edit(record, project, name, text, "a1")
    _write(project, {"tests/test_other.py": OTHER})
    _pytest_run(record, project, "tests/test_other.py")
    expected = [Violation(str(project / "tests" / "test_calc.py"), 1, suite.NOT_RUN_RULE, suite.NOT_RERUN.format(name="test_add"), CASE)] if charged else []
    assert _owed(record, "a1", [project / name]) == expected


def test_a_report_removed_after_the_run_owes_a_run_again(project: Path):
    record = Session()
    record.checked = {"unable": suite.MAX_UNABLE}
    record.changed_by(MAIN)
    _pytest_run(record, project, "tests/test_calc.py")
    reports.run_path_for(SESSION, str(project)).unlink()
    assert _owed(record, MAIN, [project / "calc.py"]) == [
        Violation(str(project), 1, suite.RULE, suite.MISSING, "change 1"),
    ]


def test_a_green_report_in_each_repository_settles_each_of_them(project: Path, tmp_path: Path):
    second = _second(tmp_path, {"tests/test_calc.py": PASSING})
    record = Session()
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    other = _edit(record, second, "calc.py", SWAPPED_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    _pytest_run(record, second, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc, other]) == []


def test_a_failure_in_one_checkout_is_not_charged_to_another_with_the_same_test(project: Path, tmp_path: Path):
    second = _second(tmp_path, {"tests/test_calc.py": PASSING, "tests/test_other.py": OTHER})
    record = Session()
    _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    other = _edit(record, second, "calc.py", SWAPPED_ADD)
    _pytest_run(record, second, "tests/test_other.py")
    assert _owed(record, MAIN, [other]) == []


@pytest.mark.parametrize(
    "files",
    [{"tests/test_second.py": OTHER}, {"tests/test_calc.py": FAILING}],
    ids=["other-tests", "same-test-failing-on-its-own-base"],
)
def test_a_run_in_one_repository_leaves_the_other_owing_its_own_run_judged_on_its_own_base(project: Path, tmp_path: Path, files: dict[str, str]):
    second = _second(tmp_path, files)
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    other = _edit(record, second, "calc.py", SWAPPED_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [calc, other]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NEW_RULE, suite.NEW.format(name="test_add"), CASE),
        Violation(str(second), 1, suite.RULE, suite.MISSING, "change 2"),
    ]




STAMP = 1_800_000_000 * 1_000_000_000
SECOND = 1_000_000_000
JUNIT = '<?xml version="1.0"?>\n<testsuites><testsuite name="pytest"><testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>\n'


def _only(record: Session) -> dict:
    (run_of_session,) = record.tested.values()
    return run_of_session


def _report_at(stamp: int, started: int | None = None) -> None:
    path = reports.path_for(SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_junit(started), encoding="utf-8")
    os.utime(path, ns=(stamp, stamp))


def _junit(started: int | None) -> str:
    timestamp = "" if started is None else f' timestamp="{datetime.fromtimestamp(started // SECOND, UTC).isoformat()}"'
    return f'<?xml version="1.0"?>\n<testsuites><testsuite name="pytest"{timestamp}><testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>\n'


def _coverage_at(stamp: int) -> None:
    path = reports.coverage_path_for(SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    os.utime(path, ns=(stamp, stamp))


@pytest.mark.parametrize(
    ("started", "written", "expected"),
    [
        pytest.param(None, 5, 5, id="test_a_recorded_report_run_stores_the_coverage_stamp_its_own_run_wrote"),
        pytest.param(None, -20, -20, id="test_a_report_without_a_timestamp_keeps_a_coverage_file_written_twenty_seconds_before_it"),
        pytest.param(None, -40, None, id="test_a_report_without_a_timestamp_drops_a_coverage_file_written_forty_seconds_before_it"),
        pytest.param(-10, -5, -5, id="test_a_report_with_a_timestamp_keeps_a_coverage_file_written_five_seconds_before_it_after_the_run_started"),
        pytest.param(-10, -11, None, id="test_a_report_with_a_timestamp_drops_a_coverage_file_written_before_the_run_started"),
    ],
)
def test_the_coverage_file_is_kept_or_dropped_by_its_stamp_against_the_run(started: int | None, written: int, expected: int | None):
    _report_at(STAMP, started=None if started is None else STAMP + started * SECOND)
    _coverage_at(STAMP + written * SECOND)
    record = Session()
    suite.record_run(record, {"session_id": SESSION})
    assert _only(record)["coverage"] == (None if expected is None else STAMP + expected * SECOND)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"error": "boom", "tool_response": {"stdout": "a", "stderr": "b"}}, "boom\na\nb\n"),
        ({"tool_response": {"stdout": "a"}}, "\na\n\n"),
        ({"tool_response": {"stderr": "b"}}, "\n\nb\n"),
        ({"tool_response": "plain"}, "\nplain"),
        ({"tool_response": None}, "\n"),
    ],
)
def test_output_joins_the_error_and_the_streams_in_order(payload: dict, expected: str):
    assert suite.output(payload) == expected


def test_output_reads_only_the_tail_of_a_persisted_file(tmp_path: Path):
    log = tmp_path / "output.txt"
    log.write_bytes(b"x" * 20_000 + b"TAIL")
    payload = {"tool_response": {"persistedOutputPath": str(log)}}
    assert suite.output(payload) == "\n\n\n" + "x" * 16_380 + "TAIL"


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        pytest.param(b"abc", "\n\n\nabc", id="test_output_reads_a_small_persisted_file_whole"),
        pytest.param(b"ok\xff", "\n\n\nok�", id="test_output_replaces_bytes_that_are_not_utf8_in_a_persisted_file"),
    ],
)
def test_output_reads_a_persisted_file_as_utf8_with_replacements(tmp_path: Path, content: bytes, expected: str):
    log = tmp_path / "output.txt"
    log.write_bytes(content)
    payload = {"tool_response": {"persistedOutputPath": str(log)}}
    assert suite.output(payload) == expected


def test_a_head_file_that_is_not_utf8_is_read_with_replacement_characters(repository: Path):
    (repository / "src" / "bad.py").write_bytes(b"ok\xff")
    git = ["git", "-C", str(repository)]
    subprocess.run([*git, "add", "src/bad.py"], check=True)
    subprocess.run([*git, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "add"], check=True)
    assert suite._head_text(repository, "src/bad.py") == "ok�"


def test_a_failed_git_show_gives_no_text_even_when_it_printed_some(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(suite.subprocess, "run", lambda command, **options: subprocess.CompletedProcess(command, 128, stdout=b"junk"))
    assert suite._head_text(repository, "src/m.py") is None


def test_a_run_with_no_command_counts_as_no_run():
    assert suite.outcome({}) is None
    assert suite.outcome({"tool_input": {}}) is None


def test_a_summary_run_advances_the_clock_and_keeps_the_stamp_it_had():
    record = Session()
    record.tested[""] = {"at": 1, "green": False, "stamp": 7}
    payload = {"tool_input": {"command": "pytest -q"}, "tool_response": {"stdout": "12 passed in 0.3s"}}
    suite.record_run(record, payload)
    assert record.clock == 1
    assert record.tested[""] == {"at": 1, "green": True, "stamp": 7}


def test_a_repository_without_a_run_answers_a_failed_run_at_clock_zero(repository: Path):
    assert suite.last_run(Session(), repository) == {"at": 0, "green": False}


@pytest.mark.parametrize(
    ("clocks", "agent", "expected"),
    [
        ({"a": 3, "b": 5}, suite.MAIN, 5),
        ({}, suite.MAIN, 0),
        ({"a": 3}, "a", 3),
        ({"a": 3}, "z", 0),
    ],
)
def test_the_main_thread_takes_the_latest_clock_and_a_subagent_its_own(clocks: dict[str, int], agent: str, expected: int):
    assert suite._latest_of(clocks, agent) == expected


@pytest.mark.parametrize(
    ("case", "classname", "name", "function"),
    [
        ("tests.test_m::test_one", "tests.test_m", "test_one", "test_one"),
        ("tests.test_m::Cls::test_one[1-2]", "tests.test_m", "Cls::test_one[1-2]", "Cls::test_one"),
    ],
)
def test_a_case_splits_into_its_module_its_name_and_its_function(case: str, classname: str, name: str, function: str):
    assert suite._classname(case) == classname
    assert suite._name(case) == name
    assert suite._function(case) == function


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        (suite.NEW_RULE, suite.RULE),
        (suite.NOT_RUN_RULE, suite.RULE),
        (suite.ADDED_RULE, suite.ADDED_RULE),
        (suite.RULE, suite.RULE),
    ],
)
def test_a_hard_finding_is_softened_and_a_soft_one_is_kept(rule: str, expected: str):
    assert suite._soft(Violation("p.py", 1, rule, "m", "a")) == Violation("p.py", 1, expected, "m", "a")


def _finding(index: int) -> Violation:
    return Violation("/r/f.py", 1, suite.NEW_RULE, "m", str(index))


def test_twenty_findings_are_all_listed():
    found = [_finding(index) for index in range(20)]
    assert suite._capped(Path("/r"), found) == found


def test_twenty_one_findings_list_twenty_and_a_more_violation():
    found = [_finding(index) for index in range(21)]
    more = Violation("/r", 1, suite.NEW_RULE, "and 1 more tests fail or were not run, in f.py", "more")
    assert suite._capped(Path("/r"), found) == [*found[:20], more]


@pytest.mark.parametrize(
    ("passed", "failed", "skipped", "case", "expected"),
    [
        (set(), {"tests.m::test_old"}, set(), "tests.m::test_old[1]", True),
        ({"tests.m::test_new"}, set(), set(), "tests.m::test_old[1]", False),
        (set(), set(), {"tests.m::test_old"}, "tests.m::test_old[1]", True),
    ],
)
def test_a_parametrized_case_is_renamed_only_by_a_case_of_its_own_function(passed: set[str], failed: set[str], skipped: set[str], case: str, *, expected: bool):
    check = suite._Check(Session(), 0, [], reports.Report(0, frozenset(passed), frozenset(failed), frozenset(skipped)))
    assert suite._renamed(check, case) is expected


def test_a_test_module_outside_the_root_is_no_test_file(tmp_path: Path):
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "test_x.py"
    outside.write_text("def test_a():\n    assert 1 == 1\n", encoding="utf-8")
    assert suite._test_file(outside, root) is None


def test_a_missing_test_module_is_no_test_file(repository: Path):
    assert suite._test_file(repository / "test_missing.py", repository) is None


def test_a_test_module_without_a_test_function_is_no_test_file(repository: Path):
    (repository / "test_helper.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    assert suite._test_file(repository / "test_helper.py", repository) is None
