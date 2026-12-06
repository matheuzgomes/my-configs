import subprocess
from pathlib import Path

import pytest

from quality_gates import coverage_gate, hooks, reports, state, suite, working_run
from quality_gates.violation import Violation

CLEAN = "def total(values):\n    return sum(values)\n"


def _commit(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", name], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-q", "-m", "base"],
        check=True,
    )
    return path


@pytest.mark.parametrize(("response", "expected"), [({"type": "create"}, ""), ({"type": "update"}, "old\n")])
def test_original_of_a_file_without_original_text(repository: Path, response: dict, expected: str) -> None:
    path = _commit(repository, "src/a.py", "old\n")
    assert hooks._original(path, response, "new\n") == expected


def test_session_changes_keeps_python_files_only(repository: Path) -> None:
    script = repository / "src" / "a.py"
    script.write_text("new\n", encoding="utf-8")
    notes = repository / "src" / "notes.txt"
    notes.write_text("new notes\n", encoding="utf-8")
    originals = {str(script): "old\n", str(notes): "old notes\n"}
    assert hooks._session_changes(originals) == [(script, "old\n", "new\n")]


def _coverage_gate_returns(monkeypatch: pytest.MonkeyPatch, found: list[Violation]) -> None:
    def fake(top: Path, group: list, tests: list[str], measured: dict | None = None) -> list[Violation]:
        return found

    monkeypatch.setattr(coverage_gate, "owed", fake)


def _unimported_and_ordinary() -> list[Violation]:
    return [
        Violation("src/a.py", 1, "coverage", "not run", "ordinary"),
        Violation("src/a.py", 2, "coverage", "not imported", coverage_gate.UNIMPORTED_ANCHOR),
    ]


@pytest.mark.parametrize(
    ("tests", "kept"),
    [
        pytest.param(["t1.py", "t2.py"], [0, 1], id="test_unimported_violations_are_kept_within_the_test_budget"),
        pytest.param(["t1.py", "t2.py", "t3.py"], [0], id="test_unimported_violations_are_dropped_past_the_test_budget"),
    ],
)
def test_unimported_violations_follow_the_test_budget(monkeypatch: pytest.MonkeyPatch, tests: list[str], kept: list[int]) -> None:
    monkeypatch.setattr(working_run, "MAX_TESTS", 2)
    violations = _unimported_and_ordinary()
    _coverage_gate_returns(monkeypatch, violations)
    assert hooks._repository_coverage(Path("/repo"), [], tests, None) == [violations[index] for index in kept]


@pytest.mark.parametrize(
    ("stamp", "digest"),
    [
        (3, "ba35b14bf0da0765d36f8b7b2b220dcccfcaa927e63ce4ab1f1f6b28a3708057"),
        (None, "5ad43413ac1444e7266f103692c7df903f8d8002eb81ee04c534db2a93c6f3c4"),
    ],
)
def test_coverage_key_digests_the_repository_shape_and_stamp(stamp: int | None, digest: str) -> None:
    plans = [(Path("/repo"), [(Path("/repo/src/a.py"), "old\n", "new\n")], ["tests/test_a.py"])]
    assert hooks._coverage_key(plans, stamp) == digest


def _suite_owed_returns(monkeypatch: pytest.MonkeyPatch, found: list[Violation]) -> None:
    def fake(record: state.Session, agent: str, changed: list[Path], session_id: str = "") -> list[Violation]:
        return found

    monkeypatch.setattr(suite, "owed", fake)


def test_owed_tests_skip_the_coverage_check(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = repository / "src" / "a.py"
    path.write_text(CLEAN, encoding="utf-8")
    record = state.Session()
    record.remember(str(path), "", state.MAIN)
    tests_violation = Violation(str(path), 1, "tests", "tests owed", "owed")
    _suite_owed_returns(monkeypatch, [tests_violation])
    _coverage_gate_returns(monkeypatch, [Violation(str(path), 1, "coverage", "not run", "gap")])
    assert hooks._owed(record, state.MAIN, {}) == [tests_violation]


def test_subagent_coverage_is_measured_for_the_subagent(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = repository / "src" / "a.py"
    path.write_text(CLEAN, encoding="utf-8")
    record = state.Session()
    record.remember(str(path), "", "sub")

    def measured(record: state.Session, agent: str, session_id: str, top: Path) -> dict[str, set[int]] | None:
        return {str(path): {1}} if agent == "sub" else None

    def gate(top: Path, group: list, tests: list[str], measured_lines: dict[str, set[int]] | None = None) -> list[Violation]:
        return [Violation(str(path), 1, "coverage", "measured" if measured_lines else "unmeasured", "gap")]

    _suite_owed_returns(monkeypatch, [])
    monkeypatch.setattr(suite, "session_coverage", measured)
    monkeypatch.setattr(coverage_gate, "owed", gate)
    assert hooks._owed(record, "sub", {"agent_id": "sub"}) == [Violation(str(path), 1, "coverage", "measured", "gap")]


def test_a_sessionless_run_report_plans_its_test_file(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = repository / "src" / "a.py"
    path.write_text(CLEAN, encoding="utf-8")
    _commit(repository, "tests/test_a.py", "def test_x():\n    pass\n")
    report = reports.run_path_for("", "")
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('<testsuite><testcase classname="tests.test_a" name="test_x"/></testsuite>', encoding="utf-8")
    record = state.Session()
    record.remember(str(path), "", state.MAIN)

    def gate(top: Path, group: list, tests: list[str], measured_lines: dict[str, set[int]] | None = None) -> list[Violation]:
        return [Violation(str(path), 1, "coverage", ",".join(tests), "gap")]

    _suite_owed_returns(monkeypatch, [])
    monkeypatch.setattr(coverage_gate, "owed", gate)
    assert hooks._owed(record, state.MAIN, {}) == [Violation(str(path), 1, "coverage", "tests/test_a.py", "gap")]
