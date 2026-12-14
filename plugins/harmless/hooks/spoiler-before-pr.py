#!/usr/bin/env python3
"""PreToolUse hook on Bash: gh pr create or gh pr edit is denied until the session has invoked the harmless:spoiler skill."""

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_calls import invoked

PR_WRITE = re.compile(
    r"(?:^|[;&|({\n]|\$\()\s*(?:(?:[A-Za-z_]\w*=\S*|sudo|env|time|command|exec|then|do|else)\s+)*"
    r"gh\s+(?:(?:-R|--repo)(?:\s+|=)\S+\s+)?pr\s+(?:create|edit)\b"
)
REASON = (
    "Blocked: invoke the harmless:spoiler skill before gh pr create or gh pr edit; "
    "it writes the title and body the reviewer reads."
)


def is_pr_write(payload: dict[str, Any]) -> bool:
    tool_input = payload.get("tool_input")
    command: object = tool_input.get("command") if isinstance(tool_input, dict) else None
    return payload.get("tool_name") == "Bash" and isinstance(command, str) and PR_WRITE.search(command) is not None


def blocked(payload: dict[str, Any]) -> bool:
    if not is_pr_write(payload):
        return False
    skills: frozenset[str] | None = invoked(payload)
    return skills is not None and "spoiler" not in skills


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
