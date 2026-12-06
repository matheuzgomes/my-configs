from pathlib import Path

import pytest

from quality_gates import coverage_gate, file_gates, main_edits, running, source, tools, working_run
from quality_gates.state import Session
from quality_gates.violation import Violation

CALC = "def add(a, b):\n    return a + b\n"
EDITED_CALC = "def add(a, b):\n    return a - b\n"
ALL_LINES = frozenset({1})


def _unparsable_message(detail: str) -> str:
    return f"the file does not parse ({detail}): fix the syntax"


def test_an_unparsable_edit_is_reported_at_the_line_of_the_error():
    before = "x = 1\ny = 2\nz = 3\n"
    after = "x = 1\ny = 2\nz = (\n"
    assert file_gates.check(Path("calc.py"), before, after) == [
        Violation("calc.py", 3, "syntax", _unparsable_message("'(' was never closed"), "syntax"),
    ]


def test_an_unparsable_edit_without_a_line_number_is_reported_at_line_one(monkeypatch: pytest.MonkeyPatch):
    before = "x = 1\n"
    after = "x = (\n"

    def fake_syntax_error(text: str) -> SyntaxError | None:
        return SyntaxError("broken") if text == after else None

    monkeypatch.setattr(source, "syntax_error", fake_syntax_error)
    assert file_gates.check(Path("calc.py"), before, after) == [
        Violation("calc.py", 1, "syntax", _unparsable_message("broken"), "syntax"),
    ]


def test_a_changed_module_with_no_test_to_run_owes_nothing(tmp_path: Path):
    (tmp_path / "calc.py").write_text("x = 2\n", encoding="utf-8")
    owed = coverage_gate.owed(tmp_path, [(tmp_path / "calc.py", "x = 1\n", "x = 2\n")], [], {"calc.py": {1}})
    assert owed == []


def test_a_measured_changed_line_is_owed_when_a_test_is_given(tmp_path: Path):
    path = tmp_path / "calc.py"
    path.write_text("x = 2\n", encoding="utf-8")
    owed = coverage_gate.owed(tmp_path, [(path, "x = 1\n", "x = 2\n")], ["tests/test_calc.py"], {"calc.py": {1}})
    assert owed == [Violation(str(path), 1, coverage_gate.RULE, coverage_gate.MESSAGE.format(lines="1"), "1 lines")]


def test_a_run_that_reports_no_coverage_is_skipped_and_owes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "calc.py").write_text(EDITED_CALC, encoding="utf-8")

    def available(top: Path) -> bool:
        return True

    def run(top: Path, tests: tuple[str, ...]) -> None:
        return None

    monkeypatch.setattr(working_run, "available", available)
    monkeypatch.setattr(working_run, "measures_coverage", available)
    monkeypatch.setattr(working_run, "run", run)
    owed = coverage_gate.owed(tmp_path, [(tmp_path / "calc.py", CALC, EDITED_CALC)], ["tests/test_calc.py"])
    assert owed is None
    assert tools.skipped() == {coverage_gate.CHECK}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("calc.py", True),
        ("tests/test_calc.py", False),
        ("missing.py", False),
    ],
)
def test_only_an_existing_non_test_file_under_the_repository_is_a_source(tmp_path: Path, name: str, *, expected: bool):
    (tmp_path / "calc.py").write_text(CALC, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text("", encoding="utf-8")
    assert coverage_gate._is_source(tmp_path, tmp_path / name) is expected


def test_a_file_outside_the_repository_is_not_a_source(tmp_path: Path):
    assert coverage_gate._is_source(tmp_path, Path("/elsewhere/calc.py")) is False


def test_a_changed_file_no_test_imports_is_reported_at_line_one_without_a_message_anchor():
    assert coverage_gate._violation(Path("calc.py"), "calc.py", ALL_LINES, {}) == Violation(
        "calc.py",
        1,
        coverage_gate.RULE,
        coverage_gate.UNIMPORTED,
        coverage_gate.UNIMPORTED_ANCHOR,
    )


def test_the_rule_is_off_when_its_variable_is_unset(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(main_edits.SWITCH, raising=False)
    assert main_edits.enabled() is False


def test_the_rule_is_on_when_its_variable_is_on(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(main_edits.SWITCH, "on")
    assert main_edits.enabled() is True


def test_only_the_changed_file_of_the_turn_is_reported(tmp_path: Path):
    unchanged = tmp_path / "a.py"
    changed = tmp_path / "b.py"
    unchanged.write_text("a = 1\n", encoding="utf-8")
    changed.write_text("b = 2\n", encoding="utf-8")
    record = Session()
    record.turn_texts = {str(unchanged): "a = 1\n", str(changed): "b = 1\n"}
    assert main_edits._changed(record, None, None) == [(str(changed), 1)]


@pytest.mark.parametrize(
    ("since", "kept", "working"),
    [
        pytest.param(700.0, {"a": 700.0}, True, id="test_a_subagent_silent_for_exactly_the_stale_window_is_still_working"),
        pytest.param(699.0, {}, False, id="test_a_subagent_silent_past_the_stale_window_is_no_longer_working"),
    ],
)
def test_a_subagent_silent_at_the_stale_window_edge(since: float, kept: dict[str, float], *, working: bool):
    record = Session()
    record.working = {"a": since}
    assert running.any_working(record, now=1000.0) is working
    assert record.working == kept
