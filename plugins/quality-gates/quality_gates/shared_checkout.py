"""A session's first edit in a checkout that another active session is changing goes to a worktree of its own."""

import time
from pathlib import Path

from quality_gates import environment, repo, state
from quality_gates.state import Session

SWITCH = "QUALITY_GATES_SHARED_CHECKOUT"
ACTIVE_SECONDS = 30 * 60
MAIN_REASON = (
    "quality-gates: another Claude Code session active in the last {minutes} minutes has changed files in {top}. "
    "Two sessions in one checkout mix their changes, and each one's tests and gates see the other's work. "
    "Call the EnterWorktree tool to move this session to a worktree of its own, then make the edit there. "
    "The user can share the checkout on purpose by starting Claude Code with QUALITY_GATES_SHARED_CHECKOUT=off."
)
SUBAGENT_REASON = (
    "quality-gates: another Claude Code session active in the last {minutes} minutes has changed files in {top}. "
    "Stop without editing and report this to the main chat: it moves to a worktree of its own with the EnterWorktree tool, then spawns you again."
)


def enabled() -> bool:
    """Whether the rule is on: unless the environment variable SWITCH is `off`."""
    return environment.get(SWITCH) != "off"


def review(record: Session, session_id: str, path: Path, agent: str) -> str | None:
    """The reason to deny this session's edit of `path`, or None: the session has changed nothing in the path's checkout yet and another session active in the last ACTIVE_SECONDS has."""
    top: Path | None = repo.containing(path.parent)
    if top is None or state.touches(record, top):
        return None
    others: set[str] = state.changing(top, time.time() - ACTIVE_SECONDS) - {state.safe_name(session_id)}
    if not others:
        return None
    reason: str = MAIN_REASON if agent == state.MAIN else SUBAGENT_REASON
    return reason.format(top=top, minutes=ACTIVE_SECONDS // 60)
