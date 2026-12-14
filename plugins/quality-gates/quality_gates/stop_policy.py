"""When a stop blocks, when it asks for a justification, and when it lets the violations through.

Each violation has its own budget: a releasable one blocks BLOCKS stops and is then released, a releasable one whose reply gives no justifying line blocks UNANSWERED_BLOCKS stops and is then released, a hard one blocks HARD_BLOCKS stops and is then left open. A stop blocks while any violation is inside its budget.
"""

import contextlib
import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath

from quality_gates import environment, repo
from quality_gates.state import data_folder
from quality_gates.violation import Violation

BLOCKS = 1
HARD_BLOCKS = 3
UNANSWERED_BLOCKS = 2
UNANSWERED = "released after two blocks without a justification line"
INTERNAL_TOOL = "SubagentHandback"
BLOCK_BYTES = 64 * 1024


CLAIM = re.compile(r"^(?:-\s+)?`?(?P<path>[^`:\s]+)(?::(?P<start>\d+)(?:-(?P<end>\d+))?)?`?:\s*(?P<rule>[\w-]+)\s*:\s*(?P<why>\S.*)$")


class Verdict(StrEnum):
    """What the stop does."""

    CLEAN = "clean"
    FIX = "fix"
    JUSTIFY = "justify"
    RELEASE = "release"
    OPEN = "open"


@dataclass(frozen=True, slots=True)
class Decision:
    """The verdict, the record the next stop starts from, and the violation keys by fate at this stop."""

    verdict: Verdict
    record: dict
    blocking: tuple[str, ...] = ()
    released: tuple[str, ...] = ()
    left_open: tuple[str, ...] = ()


def _verdict(seen: dict[str, int], blocking: tuple[str, ...], released: tuple[str, ...], hard: Collection[str], unjustified: Collection[str]) -> Verdict:
    """CLEAN without keys; while some key blocks, JUSTIFY when a releasable one is at its last block or still lacks its line, else FIX; otherwise RELEASE or OPEN."""
    if not seen:
        return Verdict.CLEAN
    if blocking:
        return Verdict.JUSTIFY if any(key not in hard and (seen[key] == BLOCKS or key in unjustified) for key in blocking) else Verdict.FIX
    return Verdict.RELEASE if released else Verdict.OPEN


def _releasable_budget(key: str, unjustified: Collection[str]) -> int:
    """The stops a releasable key blocks: UNANSWERED_BLOCKS when its reply gives no justifying line, else BLOCKS."""
    return UNANSWERED_BLOCKS if key in unjustified else BLOCKS


def decide(record: dict, keys: list[str], hard: Collection[str] = (), unjustified: Collection[str] = ()) -> Decision:
    """Each violation key has its own budget: a releasable key blocks BLOCKS stops and is then released; a hard key blocks HARD_BLOCKS stops and is then left open.

    `seen` counts, per key, the stops at which the key was present; a key absent at a stop is dropped from the record, so a key that comes back starts again.
    A stop blocks while any key is inside its budget, and the decision lists only those keys as blocking.
    A releasable key in `unjustified` has no justifying line in the reply: it blocks UNANSWERED_BLOCKS stops and is then released.
    """
    previous = record.get("seen", {})
    seen = {key: previous.get(key, 0) + 1 for key in sorted(set(keys))}
    released = tuple(key for key, count in seen.items() if key not in hard and count > _releasable_budget(key, unjustified))
    left_open = tuple(key for key, count in seen.items() if key in hard and count > HARD_BLOCKS)
    blocking = tuple(key for key in seen if key not in released and key not in left_open)
    return Decision(_verdict(seen, blocking, released, hard, unjustified), {"seen": seen}, blocking, released, left_open)


def left_open(count: int) -> str:
    """The message when a stop ends with hard violations still open."""
    return f"quality-gates left {count} violation(s) open after {HARD_BLOCKS} blocks without progress"


def reason(verdict: Verdict, listing: str, never: Sequence[str] = ()) -> str:
    """The block message Claude reads, listing only the blocking violations; `never` names the rules that no justification lets through."""
    head = "quality-gates blocked this stop:"
    if verdict == Verdict.JUSTIFY:
        tail = (
            "Fix each one. When the task is done and one still cannot be fixed, end your reply with one line per violation, "
            "`path: rule: why it stays`; the next stop lets it through. "
            "While the task still has steps left, keep working: the next stop asks again."
        )
    else:
        tail = "Resolve each one before you finish."
    if never:
        tail += f" These never pass: {', '.join(never)}."
    return f"{head}\n{listing}\n{tail}"


def last_reply(payload: dict) -> str:
    """The text of the agent's last reply, from the event or from its transcript."""
    if payload.get("last_assistant_message"):
        return str(payload["last_assistant_message"])
    transcript = payload.get("agent_transcript_path") or payload.get("transcript_path")
    if not transcript:
        return ""
    try:
        for line in lines_backwards(Path(transcript)):
            if text := assistant_text(line.decode(errors="replace")):
                return text
    except OSError:
        return ""
    return ""


def lines_backwards(path: Path) -> Iterator[bytes]:
    """The file's lines from the last to the first, read in blocks from its end so a long file is not loaded whole."""
    with path.open("rb") as sink:
        size = os.fstat(sink.fileno()).st_size
        carry = b""
        for end in range(size, 0, -BLOCK_BYTES):
            start = max(end - BLOCK_BYTES, 0)
            sink.seek(start)
            head, *inner = (sink.read(end - start) + carry).split(b"\n")
            carry = head
            yield from reversed(inner)
    yield carry


def assistant_text(line: str) -> str:
    """The text of an assistant entry of a transcript, or empty text for any other line."""
    try:
        entry = json.loads(line)
    except ValueError:
        return ""
    if not isinstance(entry, dict) or entry.get("type") != "assistant":
        return ""
    content = entry.get("message", {}).get("content", [])
    return "\n".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")


def release(released: list[tuple[Violation, str]], session_id: str) -> Path:
    """Log every released violation with its justification; return the log's path."""
    log = data_folder() / "released.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    moment = datetime.now(UTC).isoformat(timespec="seconds")
    with log.open("ab") as sink:
        for violation, why in released:
            sink.write((json.dumps(_entry(violation, why, moment, session_id)) + "\n").encode())
    return log


def log_block(session_id: str, agent: str, decision: Decision, violations: list[Violation]) -> None:
    """Append one line for a block to the blocks log; a failed write is dropped, never raised."""
    entry = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "session": session_id,
        "agent": agent,
        "verdict": str(decision.verdict),
        "count": max(decision.record.get("seen", {}).values(), default=0),
        "rules": dict(Counter(violation.rule for violation in violations)),
    }
    with contextlib.suppress(OSError):
        log = data_folder() / "blocks.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as sink:
            sink.write((json.dumps(entry) + "\n").encode())


def _entry(violation: Violation, why: str, moment: str, session_id: str) -> dict:
    path = Path(violation.path)
    top = repo.root(path)
    return {
        "date": moment,
        "session": session_id,
        "repo": _remote(top) or top.name,
        "file": path.relative_to(top).as_posix(),
        "line": violation.line,
        "rule": violation.rule,
        "anchor": violation.anchor,
        "justification": why,
    }


def justification(reply: str, violation: Violation) -> str | None:
    """The why of the last reply line shaped `path: rule: why` that names the violation's file, rule and line, or None when no line does; a why that names the hand-back tool is no reason at all.

    A claim without a line names line 1 only, where file-level violations sit. `start-end` is inclusive and `start` alone names that one line.
    """
    found: str | None = None
    for line in reply.splitlines():
        claim = CLAIM.match(line.strip())
        if claim is not None and _covers(claim, violation) and INTERNAL_TOOL not in claim["why"]:
            found = claim["why"].strip()
    return found


def _covers(claim: re.Match[str], violation: Violation) -> bool:
    return claim["rule"] == violation.rule and _names(violation.path, claim["path"]) and violation.line in _lines(claim)


def _lines(claim: re.Match[str]) -> range:
    if claim["start"] is None:
        return range(1, 2)
    start = int(claim["start"])
    return range(start, int(claim["end"] or start) + 1)


def _names(path: str, claimed: str) -> bool:
    """An absolute claim names the file by its full path; a relative one by its path inside its repository, `.` being the repository itself; outside every repository a relative claim names nothing.

    A violation that already carries a relative path, as a reviewer's finding does, is named by that same path.
    """
    if PurePosixPath(claimed).is_absolute() or not PurePosixPath(path).is_absolute():
        return PurePosixPath(claimed) == PurePosixPath(path)
    top = repo.containing(Path(path))
    return top is not None and PurePosixPath(claimed) == PurePosixPath(Path(path).relative_to(top).as_posix())


def _remote(top: Path) -> str:
    shown = subprocess.run(
        ["git", "-C", str(top), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        env=environment.snapshot(),
    )
    return shown.stdout.strip().removesuffix(".git").rpartition("/")[2] if shown.returncode == 0 else ""
