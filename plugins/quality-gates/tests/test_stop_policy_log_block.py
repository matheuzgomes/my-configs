import json
from pathlib import Path

import pytest

from quality_gates.stop_policy import Decision, Verdict, log_block
from quality_gates.violation import Violation

VIOLATION = Violation("src/a.py", 1, "C901", "m", "x")


def read_entries(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "blocks.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize(
    ("record", "count"),
    [({"seen": {"a": 3, "b": 1}}, 3), ({"seen": {}}, 0), ({}, 0)],
)
def test_block_count_is_the_largest_seen_count_or_zero(plugin_data: Path, record: dict, count: int) -> None:
    log_block("s1", "main", Decision(Verdict.FIX, record), [VIOLATION])
    assert read_entries(plugin_data)[0]["count"] == count


def test_log_block_creates_a_missing_nested_data_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "missing" / "data"
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(folder))
    log_block("s1", "main", Decision(Verdict.FIX, {"seen": {"a": 1}}), [VIOLATION])
    entries = read_entries(folder)
    assert len(entries) == 1
    assert entries[0]["session"] == "s1"


def test_log_block_appends_each_line_as_utf8(plugin_data: Path) -> None:
    for _ in range(2):
        log_block("s1", "café — ok", Decision(Verdict.FIX, {"seen": {"a": 1}}), [VIOLATION])
    lines = (plugin_data / "blocks.jsonl").read_bytes().decode("utf-8").splitlines()
    assert [json.loads(line)["agent"] for line in lines] == ["café — ok", "café — ok"]
