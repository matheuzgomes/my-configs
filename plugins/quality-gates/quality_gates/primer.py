"""The rules the gates enforce, handed to an agent when its session or subagent starts.

Claude Code accepts `hookSpecificOutput.additionalContext` from both SessionStart and SubagentStart,
and caps that text at 10,000 characters; the primer stays far below it. The design review is owed by
the main agent at its stop, so only a SessionStart primer names it, and only while the review is on.
"""

from quality_gates import cognitive, integrity, review_gate

TITLE = "quality-gates checks Python changes; write to pass these rules the first time:"
RULES = (
    "- The hook lints each edit: skip your own ruff and formatter runs; fix what it reports on lines "
    "you change. Frequent findings: a datetime carries "
    "a timezone (datetime.now(UTC), tzinfo=UTC); a boolean parameter is keyword-only; an except names the "
    "exceptions the call raises; a function takes at most 5 parameters.",
    f"- Keep cognitive complexity at {cognitive.LIMIT} or below per function; one above it must not grow.",
    "- No new comment, pragma (noqa, type: ignore, pylint:) or bare string; docstrings are fine.",
    "- No pass-through function to a same-named callee, except decorators and abstract overrides.",
    "- No function near-copying another in its package (80% similar; 90% in tests): extract what they share; "
    "merge similar tests with parametrize.",
    "- Never loosen gate config (lint, types, coverage, pytest, pre-commit, CI); tightening is fine.",
    "- Every source line you add runs in a test you write or extend.",
    "- Run pytest when you need its answer; the stop reruns your tests: none that passed may fail now.",
    "- No argument equal to its default; tests assert results, never the arguments a fake received.",
    "- Before you write Python, have harmless:modern-python loaded; before a test, also harmless:writing-tests.",
    "- In tests: no skip or xfail, empty parametrize, assert on a constant, missing assertion.",
    f"- Hypothesis tests: max_examples to {integrity.MIN_EXAMPLES} or more; never phases or "
    "suppress_health_check; pass each setting by name, never through **options.",
)
REVIEW_RULE = (
    "- Once gates pass, stop owes a design review: run design-reviewer, triage findings: "
    "copy its path:line or path:start-end token exactly as the reviewer wrote it, then `: accepted: why` or "
    "`: rejected: why`; after fixing accepted findings, run design-reviewer once more: two reviews at most."
)


def session_start(payload: dict) -> dict:
    """The primer as the hook answer for SessionStart or SubagentStart."""
    event = payload.get("hook_event_name", "SessionStart")
    return {
        "hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": "\n".join((TITLE, *RULES, *_review(event))),
        }
    }


def _review(event: str) -> tuple[str, ...]:
    return (REVIEW_RULE,) if event == "SessionStart" and review_gate.enabled() else ()
