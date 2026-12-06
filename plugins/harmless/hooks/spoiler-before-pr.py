#!/usr/bin/env python3
"""PreToolUse hook on Bash: gh pr create or gh pr edit is denied until the session has invoked the harmless:spoiler skill."""

import json
import re
import sys
from pathlib import Path
from typing import Any

PR_WRITE = re.compile(
    r"(?:^|[;&|({\n]|\$\()\s*(?:(?:[A-Za-z_]\w*=\S*|sudo|env|time|command|exec|then|do|else)\s+)*"
    r"gh\s+(?:(?:-R|--repo)(?:\s+|=)\S+\s+)?pr\s+(?:create|edit)\b"
)
TRANSCRIPT_KEYS = ("agent_transcript_path", "transcript_path")
SKILLS = frozenset({"harmless:spoiler", "spoiler"})
REASON = (
    "Blocked: invoke the harmless:spoiler skill before gh pr create or gh pr edit; "
    "it writes the title and body the reviewer reads."
)


def is_pr_write(payload: dict[str, Any]) -> bool:
    tool_input = payload.get("tool_input")
    command: object = tool_input.get("command") if isinstance(tool_input, dict) else None
    return payload.get("tool_name") == "Bash" and isinstance(command, str) and PR_WRITE.search(command) is not None


def read_transcript(raw: object) -> list[str] | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return Path(raw).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None


def readable_transcripts(payload: dict[str, Any]) -> list[list[str]]:
    transcripts = [read_transcript(payload.get(key)) for key in TRANSCRIPT_KEYS]
    return [lines for lines in transcripts if lines is not None]


def parse(line: str) -> Any:
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def assistant_blocks(entry: Any) -> list[Any]:
    if not isinstance(entry, dict) or entry.get("type") != "assistant":
        return []
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, list) else []


def is_skill_call(block: Any) -> bool:
    if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("name") != "Skill":
        return False
    tool_input = block.get("input")
    return isinstance(tool_input, dict) and tool_input.get("skill") in SKILLS


def spoiler_invoked(lines: list[str]) -> bool:
    return any(is_skill_call(block) for line in lines for block in assistant_blocks(parse(line)))


def blocked(payload: dict[str, Any]) -> bool:
    if not is_pr_write(payload):
        return False
    transcripts = readable_transcripts(payload)
    return bool(transcripts) and not any(spoiler_invoked(lines) for lines in transcripts)


def main() -> None:
    payload: dict[str, Any] = json.load(sys.stdin)
    if blocked(payload):
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": REASON,
                }
            },
            sys.stdout,
        )


if __name__ == "__main__":
    main()
