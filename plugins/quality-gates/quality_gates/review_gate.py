"""The design review the main agent owes before it stops: one that covers the session's changes, then a triage of its findings."""

import hashlib
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

from quality_gates import environment, repo, source
from quality_gates.state import Session
from quality_gates.stop_policy import assistant_text, last_reply
from quality_gates.violation import Violation

REVIEWER = "design-reviewer"
SWITCH = "QUALITY_GATES_REVIEW"
REVIEW_RULE = "design-review"
TRIAGE_RULE = "review-triage"
MAX_ROUNDS = 2
SMALL_TEST_CHANGE: int = 20
FINDING = re.compile(r"^\s*-\s+`?([^\s`]+:\d+(?:-\d+)?)`?\s+[—–-]", re.MULTILINE)
VERDICT = r"[`*]*\s*:\s*(?:accepted|rejected|aceito|rejeitado)\s*[:.]\s*\S"
REVIEW_MESSAGE = (
    "no design review covers this file as it stands: run the design-reviewer agent "
    "(quality-gates:design-reviewer) on the session's changes, then triage its findings"
)
TRIAGE_MESSAGE = (
    "triage this design-review finding with a line `{finding}: accepted: why` or `{finding}: rejected: why`; "
    "fix what you accept, and the next review checks the fix"
)
TOO_MANY_REVIEWS = (
    "quality-gates: these changes have had their two design reviews. Do not start another: finish the triage "
    "of the last one."
)


def enabled() -> bool:
    """Whether the review is owed; the A/B baseline turns it off with QUALITY_GATES_REVIEW=off."""
    return environment.get(SWITCH) != "off"


def is_reviewer(payload: dict) -> bool:
    """Whether the stopping subagent is the design reviewer, plugin namespace or not."""
    return is_reviewer_name(str(payload.get("agent_type")))


def is_reviewer_name(name: str) -> bool:
    """Whether an agent name, with or without its plugin namespace, is the design reviewer."""
    return name.rpartition(":")[2] == REVIEWER


def record_review(record: Session, payload: dict) -> None:
    """Keep what the review saw, the findings it reported, the byte offset where the main transcript stood, and how many reviews of changes the session has had."""
    files = fingerprint(record.originals)
    record.review = {
        "files": files,
        "findings": list(dict.fromkeys(FINDING.findall(last_reply(payload)))),
        "offset": _size(_transcript_path(payload)),
        "heads": _heads(files),
        "rounds": _rounds(record.review, files),
    }


def fingerprint(originals: dict[str, str]) -> dict[str, str]:
    """A digest of each file the session changed, as the file stands now."""
    found = {}
    for name, original in originals.items():
        current = repo.text(Path(name))
        if current is not None and current != original:
            found[name] = hashlib.sha256(current.encode()).hexdigest()[:16]
    return found


def owed(originals: dict[str, str], review: dict, payload: dict) -> list[Violation]:
    """A review for each changed file it does not cover, while the session may still ask for one; then a triage for each finding."""
    current = fingerprint(originals)
    stale = _stale(originals, current, review)
    if stale and asks_review(review, current):
        return [Violation(name, 1, REVIEW_RULE, REVIEW_MESSAGE, current[name]) for name in stale]
    if not current:
        return []
    said = "\n".join(_replies_since(payload, _start(review, _transcript_path(payload))))
    return [_untriaged(finding) for finding in review.get("findings", []) if not _triaged(finding, said)]


def _stale(originals: dict[str, str], current: dict[str, str], review: dict) -> list[str]:
    reviewed = review.get("files", {})
    stale = [name for name, digest in current.items() if reviewed.get(name) != digest]
    return [] if _small_test_change(originals, stale) else stale


def _small_test_change(originals: dict[str, str], names: list[str]) -> bool:
    if not all(source.is_test(Path(name)) for name in names):
        return False
    return _changed_total(originals, names) <= SMALL_TEST_CHANGE


def _changed_total(originals: dict[str, str], names: list[str]) -> int:
    total: int = 0
    for name in names:
        original: str = originals[name]
        current: str = repo.text(Path(name)) or ""
        total += len(source.changed_lines(original, current)) + len(source.changed_lines(current, original))
    return total


def asks_review(review: dict, changed: Iterable[str]) -> bool:
    """Whether the changes may still ask for a review: the last review had fewer than MAX_ROUNDS rounds, or a changed file is one it did not see by name, or a commit landed since."""
    return review.get("rounds", 0) < MAX_ROUNDS or _new_change(review, changed) or _head_moved(review)


def _new_change(review: dict, changed: Iterable[str]) -> bool:
    reviewed = review.get("files", {})
    return any(name not in reviewed for name in changed)


def _heads(files: dict[str, str]) -> dict[str, str]:
    roots: set[Path | None] = {repo.containing(Path(name).parent) for name in files}
    return {str(root): _head(root) for root in roots if root is not None}


def _head(root: Path) -> str:
    try:
        shown = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            env=environment.snapshot(),
        )
    except OSError:
        return ""
    return shown.stdout.strip() if shown.returncode == 0 else ""


def _head_moved(review: dict) -> bool:
    return any(_head(Path(root)) != head for root, head in review.get("heads", {}).items())


def _rounds(review: dict, files: dict[str, str]) -> int:
    if _new_change(review, files) or _head_moved(review):
        return 1
    previous = review.get("rounds", 0)
    return previous + 1 if files else previous


def _triaged(finding: str, said: str) -> bool:
    return re.search(re.escape(finding) + VERDICT, said, re.IGNORECASE) is not None


def _untriaged(finding: str) -> Violation:
    path, _, span = finding.rpartition(":")
    line = int(span.partition("-")[0])
    return Violation(path, line, TRIAGE_RULE, TRIAGE_MESSAGE.format(finding=finding), finding)


def _replies_since(payload: dict, offset: int) -> list[str]:
    replies = [assistant_text(line) for line in _lines_from(_transcript_path(payload), offset)]
    return [*replies, str(payload.get("last_assistant_message") or "")]


def _transcript_path(payload: dict) -> Path | None:
    path = payload.get("transcript_path")
    return Path(path) if path else None


def _size(path: Path | None) -> int:
    try:
        return path.stat().st_size if path else 0
    except OSError:
        return 0


def _start(review: dict, path: Path | None) -> int:
    """The byte offset the review ended at; a record from before offsets counted lines, so convert that count."""
    if "offset" in review:
        return review["offset"]
    return _offset_of_line(path, review.get("mark", 0)) if path else 0


def _offset_of_line(path: Path, lines: int) -> int:
    try:
        with path.open("rb") as sink:
            return sum(len(sink.readline()) for _ in range(lines))
    except OSError:
        return 0


def _lines_from(path: Path | None, offset: int) -> list[str]:
    if path is None:
        return []
    try:
        with path.open("rb") as sink:
            sink.seek(offset)
            return sink.read().decode(errors="replace").splitlines()
    except OSError:
        return []
