from pathlib import Path

import pytest

from quality_gates import hooks, state, trace
from quality_gates.state import Session
from quality_gates.stop_policy import Decision, Verdict
from quality_gates.violation import Violation
from test_trace import PENDING_A, found


def _record(session_id: str) -> Session:
    with state.session(session_id) as record:
        return record


def _blocked_with_hard(repository: Path, session_id: str) -> None:
    violation: Violation = found(repository / "tests" / "test_x.py", rule="test-failure")
    snapshot = Session(originals={str(repository / "src" / "a.py"): ""})
    hooks._trace_main(Decision(Verdict.FIX, {}), snapshot, [violation], [], session_id)


@pytest.mark.parametrize(("judged", "expected"), [("src/b.py", PENDING_A), ("src/a.py", "")])
def test_clean_stop_settles_only_the_files_it_judged(repository: Path, monkeypatch: pytest.MonkeyPatch, judged: str, expected: str) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    trace.record(trace.PENDING, [(found(repository / "src" / "a.py"), "the note")])
    hooks._trace_main(Decision(Verdict.CLEAN, {}), Session(originals={str(repository / judged): ""}), [], [], "s1")
    assert trace.block(repository) == expected


def test_clean_stop_settles_a_hard_violation_recorded_by_an_earlier_stop(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    _blocked_with_hard(repository, "s1")
    hooks._trace_main(Decision(Verdict.CLEAN, {}), _record("s1"), [], [], "s1")
    assert trace.block(repository) == ""


def test_clean_stop_of_another_session_keeps_a_hard_violation(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    _blocked_with_hard(repository, "s1")
    hooks._trace_main(Decision(Verdict.CLEAN, {}), Session(originals={str(repository / "src" / "a.py"): ""}), [], [], "s2")
    assert trace.block(repository) != ""


def test_clean_stop_clears_the_traced_paths_of_its_session(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    _blocked_with_hard(repository, "s1")
    hooks._trace_main(Decision(Verdict.CLEAN, {}), _record("s1"), [], [], "s1")
    assert _record("s1").traced == []
