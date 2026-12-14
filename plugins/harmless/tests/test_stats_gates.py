"""Tests for the stop-gate history read from the quality-gates logs."""

import json
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from stats_gates import read_gates

SINCE: date = date(2026, 12, 1)


def _log(path: Path, entries: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")


def _block(agent: str, rules: dict[str, int], *, count: int = 1, when: str = "2026-12-02T10:00:00+00:00") -> dict[str, object]:
    return {"date": when, "session": "s1", "agent": agent, "verdict": "justify", "count": count, "rules": rules}


def test_each_blocked_stop_counts_once_per_rule_for_main_or_subagent(tmp_path: Path) -> None:
    _log(
        tmp_path / "quality-gates-inline" / "blocks.jsonl",
        [_block("main", {"tests-green": 2, "duplicate": 1}), _block("", {"tests-green": 1}), _block("a123", {"tests-green": 4})],
    )
    assert read_gates(tmp_path, SINCE).blocks == {("tests-green", "main"): 2, ("duplicate", "main"): 1, ("tests-green", "subagent"): 1}


def test_the_longest_loop_is_the_highest_repeat_count_of_a_rule(tmp_path: Path) -> None:
    _log(tmp_path / "quality-gates" / "blocks.jsonl", [_block("main", {"tests-not-run": 1}, count=3), _block("a1", {"tests-not-run": 1}, count=12)])
    assert read_gates(tmp_path, SINCE).longest_loop == {"tests-not-run": 12}


def test_entries_before_the_window_are_left_out(tmp_path: Path) -> None:
    _log(tmp_path / "quality-gates" / "blocks.jsonl", [_block("main", {"tests-green": 1}, when="2026-11-30T23:59:00+00:00")])
    assert read_gates(tmp_path, SINCE).blocks == {}


def test_every_quality_gates_folder_is_read_and_other_plugins_are_not(tmp_path: Path) -> None:
    _log(tmp_path / "quality-gates-inline" / "blocks.jsonl", [_block("main", {"duplicate": 1})])
    _log(tmp_path / "quality-gates-skills-dir" / "blocks.jsonl", [_block("main", {"duplicate": 1})])
    _log(tmp_path / "harmless-inline" / "blocks.jsonl", [_block("main", {"duplicate": 1})])
    assert read_gates(tmp_path, SINCE).blocks == {("duplicate", "main"): 2}


def test_releases_are_counted_by_rule_and_file(tmp_path: Path) -> None:
    release: dict[str, object] = {"date": "2026-12-04T10:00:00+00:00", "rule": "duplicate", "file": "target/w0/a.py"}
    _log(tmp_path / "quality-gates" / "released.jsonl", [release, release, {**release, "file": "src/b.py"}])
    assert read_gates(tmp_path, SINCE).released == {"duplicate": Counter({"target/w0/a.py": 2, "src/b.py": 1})}


@settings(max_examples=100, deadline=None)
@given(st.lists(st.text(alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\n\r"))))
def test_any_text_in_the_logs_reads_as_nothing_and_raises_nothing(lines: list[str]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        for name in ("blocks.jsonl", "released.jsonl"):
            path: Path = Path(folder) / "quality-gates" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("\n".join(lines), encoding="utf-8")
        gates = read_gates(Path(folder), SINCE)
        assert (gates.blocks, gates.longest_loop, gates.released) == ({}, {}, {})
