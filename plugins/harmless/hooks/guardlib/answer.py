"""Render a guard decision as the PreToolUse hook output and run a guard over the hook payload."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable

from guardlib.rules import Answer

Payload = dict[str, object]
GUARD_ERRORS: tuple[type[Exception], ...] = (
    ArithmeticError,
    AttributeError,
    LookupError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    re.error,
    subprocess.SubprocessError,
)


def respond(answer: Answer | None) -> str:
    """Return the hook output JSON for a decision, or an empty string when there is nothing to say."""
    if answer is None:
        return ""
    output: dict[str, object] = {
        "hookEventName": "PreToolUse",
        "permissionDecision": answer.decision,
        "permissionDecisionReason": answer.reason,
    }
    return json.dumps({"hookSpecificOutput": output})


def guarded(decide: Callable[[Payload], Answer | None]) -> int:
    """Read the hook payload from stdin, print the decision and return 0; a crash asks the developer."""
    if os.environ.get("HARMLESS_GUARDS") == "off":
        return 0
    text: str
    try:
        payload: Payload = json.load(sys.stdin)
        text = respond(decide(payload))
    except GUARD_ERRORS as error:
        text = respond(Answer("ask", f"guard error: {type(error).__name__}"))
    if text:
        print(text)
    return 0
