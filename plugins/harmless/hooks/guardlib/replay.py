"""Replays the Bash commands of past Claude Code transcripts through the guards and lists what they flag."""

import argparse
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from guardlib.fallback import fallback
from guardlib.paths import is_disposable, is_temp
from guardlib.rules import Finding, judge
from guardlib.shell import TooDeep, commands

LIMIT: int = 200
NEWLINE: str = "⏎"
DEFAULT_ROOT: Path = Path.home() / ".claude" / "projects"
UNFLAGGED: frozenset[str] = frozenset({"commit", "push-lease"})
REMOVALS: frozenset[str] = frozenset({"rm", "find-delete"})


@dataclass(frozen=True)
class Flag:
    """One replayed Bash call that the guards would flag, with its command shown in one line."""

    operation: str
    cwd: str
    command: str


@dataclass(frozen=True)
class Report:
    """How many Bash calls were replayed and which of them were flagged."""

    calls: int
    flags: tuple[Flag, ...]


def bash_calls(root: Path) -> list[tuple[str, str]]:
    """Return the unique (command, cwd) pairs of every Bash tool call under root, in first-seen order."""
    pairs: list[tuple[str, str]] = [
        pair for path in sorted(root.rglob("*.jsonl")) for pair in _file_calls(path)
    ]
    return list(dict.fromkeys(pairs))


def replay(root: Path) -> Report:
    """Judge every Bash call under root and keep the first finding of each flagged call."""
    calls: list[tuple[str, str]] = bash_calls(root)
    flags: list[Flag] = []
    for command, cwd in calls:
        flag = _call_flag(command, cwd)
        if flag is not None:
            flags.append(flag)
    return Report(calls=len(calls), flags=tuple(flags))


def main(argv: list[str] | None = None) -> int:
    """Print one line per flagged call and a summary line, then return 0."""
    parser = argparse.ArgumentParser(description="List Bash calls from past transcripts that the guards flag.")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="folder with the transcripts")
    args = parser.parse_args(argv)
    report: Report = replay(args.root)
    for flag in report.flags:
        print(f"{flag.operation}\t{flag.cwd}\t{flag.command}")
    print(_summary(report))
    return 0


def _file_calls(path: Path) -> list[tuple[str, str]]:
    try:
        lines: list[str] = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [pair for line in lines for pair in _line_calls(line)]


def _line_calls(line: str) -> list[tuple[str, str]]:
    try:
        record: object = json.loads(line)
    except json.JSONDecodeError:
        return []
    if not isinstance(record, dict):
        return []
    cwd: object = record.get("cwd")
    folder: str = cwd if isinstance(cwd, str) else ""
    found: list[str | None] = [_bash_command(item) for item in _items(record)]
    return [(command, folder) for command in found if command is not None]


def _items(record: dict[str, object]) -> list[object]:
    message: object = record.get("message")
    content: object = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, list) else []


def _bash_command(item: object) -> str | None:
    if not isinstance(item, dict) or item.get("type") != "tool_use" or item.get("name") != "Bash":
        return None
    tool_input: object = item.get("input")
    command: object = tool_input.get("command") if isinstance(tool_input, dict) else None
    return command if isinstance(command, str) else None


def _call_flag(command: str, cwd: str) -> Flag | None:
    try:
        operation: str | None = _operation(command, cwd)
    except TooDeep:
        operation = "too-deep"
    if operation is None:
        return None
    return Flag(operation=operation, cwd=cwd, command=_shown(command))


def _operation(command: str, cwd: str) -> str | None:
    try:
        parts = commands(command, cwd)
    except ValueError:
        findings = fallback(command, cwd)
    else:
        findings = [finding for finding in map(judge, parts) if finding is not None]
    flagged: list[Finding] = [finding for finding in findings if _counts(finding)]
    return flagged[0].operation if flagged else None


def _counts(finding: Finding) -> bool:
    if finding.operation in UNFLAGGED:
        return False
    if finding.operation not in REMOVALS or not finding.targets:
        return True
    return not all(_disposable(os.path.join(finding.cwd, target)) for target in finding.targets)


def _disposable(path: str) -> bool:
    return is_temp(path) or is_disposable(path)


def _shown(command: str) -> str:
    return command.replace("\n", NEWLINE)[:LIMIT]


def _summary(report: Report) -> str:
    flagged: int = len(report.flags)
    percent: float = 100 * flagged / report.calls if report.calls else 0.0
    counts: Counter[str] = Counter(flag.operation for flag in report.flags)
    per_operation: str = ", ".join(f"{name} {total}" for name, total in sorted(counts.items()))
    return f"{report.calls} calls, {flagged} flagged ({percent:.2f}%): {per_operation}"


if __name__ == "__main__":
    raise SystemExit(main())
