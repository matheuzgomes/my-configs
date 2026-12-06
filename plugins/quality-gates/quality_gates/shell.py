"""Python files that shell commands change, which the Edit and Write hooks never see.

The first time the session looks at a repository it keeps the text of every Python file already changed
there, so work that was in the tree before the session is never charged to it. Before each command it
keeps a digest of every changed Python file; after the command, a file whose digest moved is a change of
that command, judged against its text before the session's first change to it.
"""

import hashlib
import subprocess
from pathlib import Path

from quality_gates import environment, repo, tools
from quality_gates.state import Session

PYTHON_SUFFIX = ".py"
MAX_FILES = 100
RENAMED = frozenset("RC")
STATUS_WIDTH = 3

type Change = tuple[Path, str, str]


def before(record: Session, cwd: str | None, command: str) -> None:
    """Note the digest of every changed Python file before the command runs."""
    record.pending[command] = {str(path): _digest(path) for path in _look(record, cwd)}


def after(record: Session, cwd: str | None, command: str, agent: str) -> list[Change]:
    """The files the command changed, each as (path, text before the session's first change, text now)."""
    noted = record.pending.pop(command, {})
    moved = [path for path in _look(record, cwd) if _digest(path) != noted.get(str(path))]
    return [change for change in (_charge(record, path, agent) for path in moved) if change]


def _look(record: Session, cwd: str | None) -> list[Path]:
    found: list[Path] = []
    for top in _roots(cwd, record.originals):
        files = _changed(top)
        if str(top) not in record.watched:
            record.watched.append(str(top))
            record.preexisting.update({str(path): text for path in files if (text := repo.text(path)) is not None})
        found += files
    return found


def _roots(cwd: str | None, originals: dict[str, str]) -> list[Path]:
    folders = [Path(cwd)] if cwd else []
    folders += [Path(name).parent for name in originals]
    return sorted({top for top in map(repo.containing, folders) if top})


def _changed(top: Path) -> list[Path]:
    listed = subprocess.run(
        ["git", "-C", str(top), "status", "--porcelain", "-z", "--untracked-files=all"],
        capture_output=True,
        errors="replace",
        env=environment.snapshot(),
    )
    found =[top / name for name in _python_entries(listed.stdout)] if listed.returncode == 0 else []
    if len(found) <= MAX_FILES:
        return found
    tools.skip(f"the shell watch of {top} (more than {MAX_FILES} changed Python files)")
    return []


def _python_entries(status: str) -> list[str]:
    entries = iter(status.split("\0"))
    found = []
    for entry in entries:
        if entry[:1] in RENAMED:
            next(entries, None)
        if entry.endswith(PYTHON_SUFFIX):
            found.append(entry[STATUS_WIDTH:])
    return found


def _digest(path: Path) -> str:
    try:
        return hashlib.blake2b(path.read_bytes(), digest_size=16).hexdigest()
    except OSError:
        return ""


def _charge(record: Session, path: Path, agent: str) -> Change | None:
    name = str(path)
    baseline = record.originals.get(name, record.preexisting.get(name))
    if baseline is None:
        baseline = repo.head_text(path)
    current = repo.text(path)
    if current is None or current == baseline:
        return None
    return path, record.remember(name, baseline, agent), current
