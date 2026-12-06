from pathlib import Path

import pytest

from quality_gates import reports
from quality_gates.reports import Report

PASSED_CASE = b'<testsuite><testcase classname="a" name="x"/><failure/></testsuite>'
TRUNCATED = b'<testsuite><testcase classname="a" name="x"/>'


@pytest.mark.parametrize(
    ("payload", "session_id"),
    [
        ({"session_id": "s1"}, "s1"),
        ({"hook_event_name": "SessionStart"}, ""),
    ],
)
def test_announce_writes_export_line_for_session_start(
    payload: dict[str, str], session_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / "env"
    monkeypatch.setenv(reports.ENV_FILE, str(env_file))
    reports.announce(payload)
    assert env_file.read_text(encoding="utf-8") == reports.export_line(session_id)


def test_overlay_keeps_started_of_over() -> None:
    under = Report(1, frozenset({"a::kept"}), frozenset({"a::lost"}), frozenset(), 1.0)
    over = Report(2, frozenset({"b::new"}), frozenset(), frozenset(), 5.0)
    assert reports.overlay(under, over) == Report(
        2, frozenset({"b::new", "a::kept"}), frozenset({"a::lost"}), frozenset(), 5.0
    )


def test_walk_closed_case_ignores_later_failure_element() -> None:
    assert reports._outcomes(PASSED_CASE) == {"a::x": "passed"}


def test_walk_rejects_truncated_document() -> None:
    assert reports._outcomes(TRUNCATED) is None
