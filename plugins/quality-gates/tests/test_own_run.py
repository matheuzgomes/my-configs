import functools
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import reports, suite
from quality_gates.state import MAIN, Session
from quality_gates.violation import Violation
from tests.inprocess import run_pytest

SESSION = "s1"
ADD = "def add(a, b):\n    return a + b\n"
BROKEN_ADD = "def add(a, b):\n    return a - b\n"
SWAPPED_ADD = "def add(a, b):\n    return b + a\n"
PASSING = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
OTHER = "def test_other():\n    assert 'ok'.upper() == 'OK'\n"
CASE = "tests.test_calc::test_add"
PYTEST_INI = '[pytest]\naddopts = -m "not slow"\nmarkers =\n    slow: needs a service\n'
SLOW = "import pytest\n\n\n@pytest.mark.slow\ndef test_slow():\n    assert True\n"
SLOW_FAILING = "import pytest\n\n\n@pytest.mark.slow\ndef test_slow():\n    assert False\n"
ENV = 'import os\n\n\ndef test_flag():\n    assert os.environ.get("QG_FLAG") == "1"\n'
BAD = "import module_that_does_not_exist\n\n\ndef test_bad():\n    assert True\n"
DEAD = "class Checks:\n    def test_never_collected(self):\n        assert True\n"
LIB = "VALUE = 1\n"
CHANGED_LIB = "VALUE = 2\n"
LIB_TEST = "from lib import VALUE\n\n\ndef test_lib():\n    assert VALUE == 1\n"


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


def _second(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "second"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _commit(root, {".gitignore": ".venv/\n__pycache__/\n", "calc.py": ADD, "conftest.py": "", **files})
    _venv(root)
    return root


@pytest.fixture
def project(repository: Path) -> Path:
    (repository / ".gitignore").write_text(".venv/\n__pycache__/\n*.log\n", encoding="utf-8")
    _commit(repository, {"calc.py": ADD, "tests/test_calc.py": PASSING, "conftest.py": ""})
    _venv(repository)
    return repository


def _edit(record: Session, repository: Path, name: str, text: str) -> Path:
    path = repository / name
    record.originals.setdefault(str(path), path.read_text(encoding="utf-8") if path.exists() else "")
    _write(repository, {name: text})
    record.changed_by(MAIN)
    return path


def _pytest_run(record: Session, repository: Path, *arguments: str, folder: Path | None = None, process: bool = False) -> None:
    report = reports.path_for(SESSION)
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest_arguments = ["-q", "-p", "no:cacheprovider", f"--junitxml={report}", *arguments]
    if process:
        subprocess.run([sys.executable, "-m", "pytest", *pytest_arguments], cwd=folder or repository, capture_output=True, check=False)
    else:
        run_pytest(pytest_arguments, folder or repository)
    suite.record_run(record, {"session_id": SESSION, "tool_input": {"command": "pytest -q"}, "tool_response": {"stdout": "", "stderr": ""}})


def _owed(record: Session, agent: str, changed: list[Path]) -> list[Violation]:
    return suite.owed(record, agent, changed, SESSION)


@functools.cache
def _raising(top: Path, tests: tuple[str, ...]) -> None:
    raise AssertionError("the gate ran the tests again")


@functools.cache
def _unable(top: Path, tests: tuple[str, ...]) -> None:
    return None


@pytest.mark.parametrize(
    "process",
    [
        pytest.param(False, id="test_a_change_that_keeps_the_tests_green_owes_nothing"),
        pytest.param(True, marks=pytest.mark.e2e, id="test_a_change_that_keeps_the_tests_green_owes_nothing_through_the_process"),
    ],
)
def test_a_change_that_keeps_the_tests_green_owes_nothing(project: Path, *, process: bool):
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py", process=process)
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    assert _owed(record, MAIN, [calc]) == []


def test_a_change_that_breaks_a_passing_case_owes_a_new_failure(project: Path):
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    assert _owed(record, MAIN, [calc]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NEW_RULE, suite.NEW.format(name="test_add"), CASE),
    ]


def test_a_changed_module_with_no_run_and_no_changed_test_owes_a_run(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    found = _owed(record, MAIN, [calc])
    assert [violation.message for violation in found] == [suite.MISSING]


def test_a_changed_test_file_the_session_did_not_run_is_run_by_the_gate(project: Path):
    record = Session()
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [added]) == []


def test_a_failure_from_an_earlier_change_owes_a_new_failure_after_an_unrelated_run(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [calc, added]) == [
        Violation(str(project / "tests" / "test_calc.py"), 1, suite.NEW_RULE, suite.NEW.format(name="test_add"), CASE),
    ]


def test_a_failure_fixed_before_the_last_run_owes_nothing(project: Path):
    record = Session()
    calc = _edit(record, project, "calc.py", BROKEN_ADD)
    _pytest_run(record, project, "tests/test_calc.py")
    added = _edit(record, project, "tests/test_other.py", OTHER)
    _edit(record, project, "calc.py", ADD)
    _pytest_run(record, project, "tests/test_other.py")
    assert _owed(record, MAIN, [calc, added]) == []


def test_a_test_deselected_by_the_repository_config_owes_nothing(project: Path):
    _commit(project, {"pytest.ini": PYTEST_INI})
    record = Session()
    _edit(record, project, "tests/test_slow.py", SLOW)
    _pytest_run(record, project, "tests/test_calc.py")
    slow = project / "tests" / "test_slow.py"
    assert _owed(record, MAIN, [slow]) == []


def test_a_slow_test_the_config_leaves_out_owes_the_left_out_text(project: Path):
    _commit(project, {"pytest.ini": PYTEST_INI})
    record = Session()
    slow = _edit(record, project, "tests/test_slow.py", SLOW_FAILING)
    _pytest_run(record, project, "-m", "slow", "tests/test_slow.py")
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [slow]) == [
        Violation(str(slow), 1, suite.RULE, suite.LEFT_OUT.format(name="test_slow"), "tests.test_slow::test_slow"),
    ]


def test_the_session_outcome_wins_over_the_gate_run(project: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QG_FLAG", "1")
    record = Session()
    env = _edit(record, project, "tests/test_env.py", ENV)
    other = _edit(record, project, "tests/test_other.py", OTHER)
    _pytest_run(record, project, "tests/test_env.py")
    monkeypatch.delenv("QG_FLAG")
    assert _owed(record, MAIN, [env, other]) == []


def test_a_changed_test_file_that_fails_to_import_owes_a_run_and_the_run_is_not_broken(project: Path):
    record = Session()
    bad = _edit(record, project, "tests/test_bad.py", BAD)
    assert _owed(record, MAIN, [bad]) == [
        Violation(str(bad), 1, suite.NOT_RUN_RULE, suite.UNRUN, "tests.test_bad"),
    ]
    assert record.checked.get("broken") is not True


def test_a_repository_without_a_venv_owes_a_run_and_counts_the_gate_unable(project: Path):
    shutil.rmtree(project / ".venv")
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    found = _owed(record, MAIN, [calc])
    assert [violation.message for violation in found] == [suite.MISSING]
    assert record.checked.get("unable") == 1


@pytest.mark.parametrize(
    ("change_again", "reruns"),
    [
        pytest.param(False, False, id="test_a_gate_run_is_reused_while_the_session_clock_stays_put"),
        pytest.param(True, True, id="test_a_gate_run_is_repeated_after_another_change"),
    ],
)
def test_a_gate_run_is_reused_or_repeated(project: Path, monkeypatch: pytest.MonkeyPatch, *, change_again: bool, reruns: bool):
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    assert _owed(record, MAIN, [calc]) == []
    if change_again:
        _edit(record, project, "calc.py", ADD)
    monkeypatch.setattr(suite.working_run, "run", _raising)
    if reruns:
        with pytest.raises(AssertionError):
            _owed(record, MAIN, [calc])
    else:
        assert _owed(record, MAIN, [calc]) == []


def test_the_planned_tests_come_in_order_without_duplicates(project: Path):
    record = Session()
    record.failures = {str(project): [CASE]}
    other = project / "tests" / "test_other.py"
    calc = project / "calc.py"
    _write(project, {"tests/test_other.py": OTHER, "calc.py": ADD})
    assert suite.planned_tests(record, project, [other, calc], SESSION) == ["tests/test_other.py", "tests/test_calc.py"]


@pytest.mark.parametrize(
    ("checked", "rule"),
    [
        pytest.param({}, suite.NOT_RUN_RULE, id="test_a_changed_test_file_pytest_never_collects_is_not_settled"),
        pytest.param({"unable": suite.MAX_UNABLE}, suite.RULE, id="test_a_changed_test_file_pytest_never_collects_is_releasable_when_the_gate_cannot_run"),
    ],
)
def test_a_changed_test_file_pytest_never_collects(project: Path, checked: dict, rule: str):
    record = Session()
    record.checked.update(checked)
    dead = _edit(record, project, "tests/test_dead.py", DEAD)
    _pytest_run(record, project, "tests/test_calc.py")
    assert _owed(record, MAIN, [dead]) == [
        Violation(str(dead), 1, rule, suite.UNRUN, "tests.test_dead"),
    ]


def test_a_gate_run_that_could_not_be_made_is_tried_again_after_the_next_change(project: Path, monkeypatch: pytest.MonkeyPatch):
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    with monkeypatch.context() as patch:
        patch.setattr(suite.working_run, "run", _unable)
        found = _owed(record, MAIN, [calc])
    assert [violation.message for violation in found] == [suite.MISSING]
    assert record.checked.get("unable") == 1
    _edit(record, project, "calc.py", ADD)
    assert _owed(record, MAIN, [calc]) == []


def test_the_gate_stops_trying_for_the_session_after_max_unable_runs(project: Path, monkeypatch: pytest.MonkeyPatch):
    record = Session()
    _pytest_run(record, project, "tests/test_calc.py")
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    with monkeypatch.context() as patch:
        patch.setattr(suite.working_run, "run", _unable)
        assert [violation.message for violation in _owed(record, MAIN, [calc])] == [suite.MISSING]
        _edit(record, project, "calc.py", BROKEN_ADD)
        assert [violation.message for violation in _owed(record, MAIN, [calc])] == [suite.MISSING]
    assert record.checked.get("unable") == 2
    _edit(record, project, "calc.py", ADD)
    monkeypatch.setattr(suite.working_run, "run", _raising)
    assert [violation.message for violation in _owed(record, MAIN, [calc])] == [suite.MISSING]


def test_a_repository_with_nothing_to_run_still_owes_a_run_in_a_two_repository_session(project: Path, tmp_path: Path):
    second = _second(tmp_path, {"lib.py": LIB, "tests/test_lib.py": LIB_TEST})
    record = Session()
    added = _edit(record, project, "tests/test_other.py", OTHER)
    lib = _edit(record, second, "lib.py", CHANGED_LIB)
    found = _owed(record, MAIN, [added, lib])
    assert [(violation.path, violation.rule, violation.message) for violation in found] == [(str(second), suite.RULE, suite.MISSING)]


def test_a_collection_error_already_in_the_repository_does_not_void_the_gate_run(project: Path):
    _commit(project, {"pytest.ini": PYTEST_INI, "tests/test_legacy.py": BAD})
    record = Session()
    calc = _edit(record, project, "calc.py", SWAPPED_ADD)
    _pytest_run(record, project, "tests/test_legacy.py", "tests/test_calc.py")
    slow = _edit(record, project, "tests/test_slow.py", SLOW)
    assert _owed(record, MAIN, [calc, slow]) == []
