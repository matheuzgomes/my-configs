"""Where a new file came from: a Python file the change deleted, whose lines the new file carries.

A file moved or split out of another arrives with an empty baseline, so every line of it would read as
written by the session. Judged against the deleted file it came from, only the lines that really changed
count.
"""

import subprocess
from pathlib import Path

from quality_gates import environment, repo
from quality_gates.shell import Change

MIN_SHARE = 0.5
MAX_CANDIDATES = 100


def with_origins(changes: list[Change]) -> list[Change]:
    """The changes, with the empty baseline of each new file replaced by the file it was moved from."""
    deleted: dict[Path, dict[str, str]] = {}
    return [(path, original or origin(path, current, deleted), current) for path, original, current in changes]


def origin(path: Path, current: str, deleted: dict[Path, dict[str, str]]) -> str:
    """The HEAD text of the deleted file that holds most of the new file's lines, or empty text.

    A deleted file counts when at least half of the new file's distinct non-blank lines were already in
    it; among those, one with the same name wins, then the larger share. `deleted` caches each
    repository's deleted files for the call.
    """
    top = repo.root(path)
    if top not in deleted:
        deleted[top] = _deleted_texts(top)
    lines = _lines(current)
    if not lines:
        return ""
    ranked = [(Path(name).name == path.name, _share(lines, text), text) for name, text in deleted[top].items()]
    eligible = [rank for rank in ranked if rank[1] >= MIN_SHARE]
    best = max(eligible, key=lambda rank: rank[:2], default=None)
    return "" if best is None else best[2]


def _deleted_texts(top: Path) -> dict[str, str]:
    listed = subprocess.run(
        ["git", "-C", str(top), "diff", "--no-renames", "--name-only", "--diff-filter=D", "-z", "HEAD", "--", "*.py"],
        capture_output=True,
        errors="replace",
        env=environment.snapshot(),
    )
    names = [name for name in listed.stdout.split("\0") if name][:MAX_CANDIDATES]
    return {name: repo.head_text(top / name) for name in names}


def _lines(text: str) -> set[str]:
    return {line.strip() for line in text.splitlines() if line.strip()}


def _share(lines: set[str], text: str) -> float:
    return len(lines & _lines(text)) / len(lines)
