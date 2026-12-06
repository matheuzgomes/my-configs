"""Which subagents are still working, so the main chat's stop waits for them."""

import time

from quality_gates import state
from quality_gates.state import Session

STALE_SECONDS = 300


def seen(record: Session, agent: str, now: float | None = None) -> None:
    """Note a sign of life from a subagent; the main chat is not tracked."""
    if not agent or agent == state.MAIN:
        return
    record.working[agent] = _now(now)


def ended(record: Session, agent: str) -> None:
    """Forget a subagent whose stop was allowed."""
    record.working.pop(agent, None)


def any_working(record: Session, now: float | None = None) -> bool:
    """Whether some subagent gave a sign of life in the last STALE_SECONDS and has not ended."""
    cutoff = _now(now) - STALE_SECONDS
    record.working = {agent: last for agent, last in record.working.items() if last >= cutoff}
    return bool(record.working)


def _now(now: float | None) -> float:
    return time.time() if now is None else now
