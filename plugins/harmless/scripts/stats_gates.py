"""Read the stop blocks and the released violations logged by the quality-gates hooks."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from stats_transcripts import json_records


@dataclass(frozen=True, slots=True)
class Gates:
    """The stop blocks per rule and side, the longest loop per rule and the releases per rule and file."""

    blocks: dict[tuple[str, str], int]
    longest_loop: dict[str, int]
    released: dict[str, Counter[str]]


def read_gates(data: Path, since: date) -> Gates:
    """Count the stop blocks and releases logged under each quality-gates folder of data since a day."""
    blocks: Counter[tuple[str, str]] = Counter()
    longest_loop: dict[str, int] = {}
    released: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for folder in data.glob("quality-gates*"):
        for entry in _entries(folder / "blocks.jsonl", since):
            _count_block(entry, blocks, longest_loop)
        for entry in _entries(folder / "released.jsonl", since):
            _count_release(entry, released)
    return Gates(blocks=dict(blocks), longest_loop=longest_loop, released=dict(released))


def _entries(path: Path, since: date) -> list[dict[str, object]]:
    """The JSON objects of a log dated on or after since."""
    return [entry for entry in json_records(path) if _in_window(entry, since)]


def _in_window(entry: dict[str, object], since: date) -> bool:
    stamp: object = entry.get("date")
    return isinstance(stamp, str) and stamp[:10] >= since.isoformat()


def _count_block(entry: dict[str, object], blocks: Counter[tuple[str, str]], longest_loop: dict[str, int]) -> None:
    rules: object = entry.get("rules")
    if not isinstance(rules, dict):
        return
    side = _side(entry.get("agent"))
    count: object = entry.get("count")
    for rule in rules:
        blocks[(rule, side)] += 1
        if isinstance(count, int):
            longest_loop[rule] = max(longest_loop.get(rule, 0), count)


def _side(agent: object) -> str:
    return "main" if agent in (None, "", "main") else "subagent"


def _count_release(entry: dict[str, object], released: defaultdict[str, Counter[str]]) -> None:
    rule: object = entry.get("rule")
    file: object = entry.get("file")
    if isinstance(rule, str) and isinstance(file, str):
        released[rule][file] += 1
