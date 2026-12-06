import json
import re
from pathlib import Path

import pytest

from quality_gates.stop_policy import assistant_text, release
from quality_gates.violation import Violation

UTC_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00")


def _line(entry: object) -> str:
    return json.dumps(entry)


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        pytest.param({"type": "assistant", "message": {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}, "a\nb", id="two-text-parts-joined-by-newline"),
        pytest.param({"type": "assistant", "message": {"content": [{"type": "text", "text": "a"}, {"type": "tool_use", "text": "zz"}]}}, "a", id="non-text-part-with-text-key-is-skipped"),
        pytest.param({"type": "assistant", "message": {"content": [{"type": "text"}, {"type": "text", "text": "b"}]}}, "\nb", id="text-part-without-text-key-is-empty"),
        pytest.param({"type": "assistant", "message": {"content": ["plain", {"type": "text", "text": "b"}]}}, "b", id="non-dict-part-is-skipped"),
        pytest.param({"type": "assistant", "message": {"content": []}}, "", id="empty-content"),
        pytest.param({"type": "assistant", "message": {}}, "", id="message-without-content"),
        pytest.param({"type": "assistant"}, "", id="entry-without-message"),
    ],
)
def test_assistant_text_joins_the_text_parts_of_an_assistant_entry(entry: dict, expected: str):
    assert assistant_text(_line(entry)) == expected


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(_line({"type": "user", "message": {"content": [{"type": "text", "text": "hi"}]}}), id="user-entry"),
        pytest.param("[]", id="json-list"),
        pytest.param('"text"', id="json-string"),
        pytest.param("3", id="json-number"),
        pytest.param("null", id="json-null"),
        pytest.param("not json", id="invalid-json"),
    ],
)
def test_lines_that_are_not_assistant_entries_have_no_text(line: str):
    assert assistant_text(line) == ""


def test_release_logs_each_violation_with_its_justification_and_a_utc_stamp(plugin_data: Path, repository: Path):
    violation = Violation(path=str(repository / "src" / "m.py"), line=3, rule="no-print", message="print found", anchor="print(x)")
    log = release([(violation, "needed for the CLI")], "s1")
    entry = json.loads(log.read_text(encoding="utf-8"))
    assert UTC_STAMP.fullmatch(entry.pop("date"))
    assert entry == {
        "session": "s1",
        "repo": "repo",
        "file": "src/m.py",
        "line": 3,
        "rule": "no-print",
        "anchor": "print(x)",
        "justification": "needed for the CLI",
    }


def test_release_writes_its_log_under_the_plugin_data_folder(plugin_data: Path, repository: Path):
    violation = Violation(path=str(repository / "src" / "m.py"), line=1, rule="r", message="m", anchor="a")
    assert release([(violation, "why")], "s1") == plugin_data / "released.jsonl"
