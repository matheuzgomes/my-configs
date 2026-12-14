#!/usr/bin/env python3
"""PreToolUse hook on Edit, Write and MultiEdit: a file a unit covers is denied until the session has invoked the unit's skill and harmless:bonsai.

A source file also owes the unit of its tests (tests/test_<name> beside it), so one denial names every skill the change will need.

A skill that skillOverrides turns off for the model (off or user-invocable-only) is not owed: the model could not invoke it.
"""

import fnmatch
import json
import re
import sys
from itertools import takewhile
from pathlib import Path, PurePosixPath
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preloaded import PRELOADED
from skill_calls import invoked

SKILLS: Path = Path(__file__).resolve().parent.parent / "skills"
GLOB_LINE: re.Pattern[str] = re.compile(r'  - "([^"]+)"')
HIDDEN: frozenset[str] = frozenset({"off", "user-invocable-only"})


def frontmatter(text: str) -> list[str]:
    lines: list[str] = text.splitlines()
    if not lines or lines[0] != "---":
        return []
    return list(takewhile(lambda line: line != "---", lines[1:]))


def path_globs(lines: list[str]) -> list[str]:
    if "paths:" not in lines:
        return []
    found: list[str] = []
    for line in lines[lines.index("paths:") + 1 :]:
        match: re.Match[str] | None = GLOB_LINE.fullmatch(line)
        if match is None:
            break
        found.append(match.group(1))
    return found


def unit_globs(folder: Path) -> list[str]:
    try:
        text: str = (folder / "SKILL.md").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return []
    return path_globs(frontmatter(text))


def units() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for folder in sorted(SKILLS.iterdir()):
        globs: list[str] = unit_globs(folder)
        if globs:
            found[folder.name] = globs
    return found


def relative(file_path: str, cwd: object) -> str:
    if not isinstance(cwd, str):
        return file_path
    try:
        return "/" + PurePosixPath(file_path).relative_to(cwd).as_posix()
    except ValueError:
        return file_path


def covering(path: str) -> list[str]:
    return [name for name, globs in units().items() if any(fnmatch.fnmatchcase(path, glob) for glob in globs)]


def edited(payload: dict[str, Any]) -> str | None:
    tool_input: object = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    file_path: object = tool_input.get("file_path")
    return file_path if isinstance(file_path, str) and file_path else None


def overrides_in(path: Path) -> dict[str, object]:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    table: object = data.get("skillOverrides") if isinstance(data, dict) else None
    return table if isinstance(table, dict) else {}


def turned_off(cwd: object) -> frozenset[str]:
    files: list[Path] = [Path.home() / ".claude" / "settings.json"]
    if isinstance(cwd, str):
        files += [Path(cwd) / ".claude" / name for name in ("settings.json", "settings.local.json")]
    table: dict[str, object] = {key: value for path in files for key, value in overrides_in(path).items()}
    return frozenset(name.removeprefix("harmless:") for name, value in table.items() if value in HIDDEN)


def tests_of(path: str) -> str:
    file: PurePosixPath = PurePosixPath(path)
    return str(file.parent / "tests" / f"test_{file.name}")


def owed(payload: dict[str, Any], file_path: str) -> list[str]:
    """The main chat has the PRELOADED skills from the session start, so it owes them only in a subagent."""
    path: str = relative(file_path, payload.get("cwd"))
    matched: list[str] = covering(path)
    if not matched:
        return []
    matched = list(dict.fromkeys([*matched, *covering(tests_of(path))]))
    known: frozenset[str] | None = invoked(payload)
    if known is None:
        return []
    names: frozenset[str] = known if payload.get("agent_id") else known | frozenset(PRELOADED)
    skipped: frozenset[str] = turned_off(payload.get("cwd"))
    return [name for name in ["bonsai", *matched] if name not in names | skipped]


def reason(file_path: str, names: list[str], seen: frozenset[str]) -> str:
    joined: str = " and ".join(f"harmless:{name}" for name in names)
    listed: str = ", ".join(sorted(seen)) or "none"
    return f"Blocked: invoke {joined} with the Skill tool before changing {file_path}; their rules apply to this file. Invoked so far: {listed}."


def main() -> None:
    payload: dict[str, Any] = json.load(sys.stdin)
    file_path: str | None = edited(payload)
    if file_path is None:
        return
    names: list[str] = owed(payload, file_path)
    if names:
        seen: frozenset[str] = invoked(payload) or frozenset()
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason(file_path, names, seen),
                }
            },
            sys.stdout,
        )


if __name__ == "__main__":
    main()
