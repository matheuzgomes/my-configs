#!/usr/bin/env python3
"""PreToolUse hook on Agent: an Explore call must name its model (haiku or sonnet) and effort (low, medium, high)."""

import json
import sys

MODELS = frozenset({"haiku", "sonnet"})
EFFORTS = frozenset({"low", "medium", "high"})
RULE = (
    "Explore needs explicit model and effort (harmless plugin, rules/agents.md): haiku/low to locate, sonnet/medium to trace a "
    "flow or gather conventions, sonnet/high to audit a whole repository. Haiku or Sonnet only."
)


def main() -> None:
    payload = json.load(sys.stdin)
    tool_input = payload.get("tool_input") or {}
    if tool_input.get("subagent_type") != "Explore":
        return
    model = tool_input.get("model")
    effort = tool_input.get("effort")
    if model in MODELS and effort in EFFORTS:
        return
    reason = f"Blocked: Explore called with model={model!r}, effort={effort!r}. {RULE}"
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
