"""The main chat changes at most MAX_LINES Python source lines in one file per user turn; a wider change belongs to an implementer subagent."""

from collections.abc import Iterable
from pathlib import Path

from quality_gates import environment, moves, repo, running, source, state
from quality_gates.state import Session

SWITCH = "QUALITY_GATES_ORCHESTRATION"
MAX_LINES = 20
SECOND = (
    "quality-gates: the main chat already changed {first} in this turn, and {path} is a second source file. "
    "A change that spans more than one source file goes to an implementer subagent (harmless rules, Implementation agents): "
    "invoke the `harmless:leash` skill, write the slice's contract and spawn it. Test files stay with you."
)
TOO_MANY = (
    "quality-gates: this takes the main chat to {lines} changed source lines in {path} in this turn, and it may change {limit}. "
    "A change of this size goes to an implementer subagent (harmless rules, Implementation agents): "
    "invoke the `harmless:leash` skill, write the slice's contract and spawn it. Test files stay with you."
)
UNDO = "The change is already in the tree: put the file back as it was before it, then delegate."


def enabled() -> bool:
    """Whether the rule is on: unless the environment variable SWITCH is `off`."""
    return environment.get(SWITCH) != "off"


def begin_turn(record: Session) -> None:
    """Start a turn: the files of the turn that ended no longer have a baseline."""
    if enabled():
        record.turn_texts.clear()


def review(record: Session, path: Path, agent: str, proposed: str | None) -> str | None:
    """The reason to deny the main chat's edit of `path` in this turn, judged as if it held `proposed`, or None."""
    if not enabled() or agent != state.MAIN or not _counts(path):
        return None
    record.turn_texts.setdefault(str(path), _disk(path))
    return _judge(record, str(path), proposed)


def before_shell(record: Session, paths: Iterable[str], agent: str) -> None:
    """Keep the text on disk, before a shell command runs, of each source file that has no baseline yet."""
    if not enabled() or agent != state.MAIN:
        return
    for path in _counted(Path(name) for name in paths):
        record.turn_texts.setdefault(str(path), _disk(path))


def after_shell(record: Session, paths: Iterable[Path], agent: str) -> str | None:
    """The reason the main chat owes after a shell command changed `paths`, or None.

    While a subagent works, nobody can tell whose change a file is, so each counted file takes its text on disk
    as its baseline. Otherwise a file with no baseline takes its HEAD text, or the text of the file it was moved
    from when HEAD has none; a file with no baseline and no origin was clean at HEAD.
    """
    if not enabled() or agent != state.MAIN:
        return None
    counted = _counted(paths)
    if running.any_working(record):
        for path in counted:
            record.turn_texts[str(path)] = _disk(path)
    else:
        _baselines(record, counted)
    return owed(record)


def taken_over(record: Session, paths: Iterable[Path], agent: str) -> None:
    """A subagent's change: each source file's baseline becomes its text on disk, so the main chat is never charged for it."""
    if not enabled() or agent == state.MAIN:
        return
    for path in _counted(paths):
        record.turn_texts[str(path)] = _disk(path)


def owed(record: Session) -> str | None:
    """The reason the main chat is over the rule in this turn, judged against the files on disk, or None."""
    if not enabled():
        return None
    reason = _judge(record)
    return None if reason is None else f"{reason} {UNDO}"


def _baselines(record: Session, paths: list[Path]) -> None:
    deleted: dict[Path, dict[str, str]] = {}
    for path in paths:
        if str(path) not in record.turn_texts:
            record.turn_texts[str(path)] = repo.head_text(path) or moves.origin(path, _disk(path), deleted)


def _judge(record: Session, proposed_key: str | None = None, proposed: str | None = None) -> str | None:
    changed = _changed(record, proposed_key, proposed)
    if len(changed) > 1:
        first, path = _pair([key for key, _ in changed], proposed_key)
        return SECOND.format(first=Path(first).name, path=Path(path).name)
    if changed and changed[0][1] > MAX_LINES:
        return TOO_MANY.format(lines=changed[0][1], path=Path(changed[0][0]).name, limit=MAX_LINES)
    return None


def _pair(keys: list[str], proposed_key: str | None) -> tuple[str, str]:
    if proposed_key in keys:
        return next(key for key in keys if key != proposed_key), proposed_key
    return keys[0], keys[1]


def _changed(record: Session, proposed_key: str | None, proposed: str | None) -> list[tuple[str, int]]:
    found = []
    for key, baseline in record.turn_texts.items():
        text = proposed if key == proposed_key and proposed is not None else _disk(Path(key))
        if text == baseline:
            continue
        lines = len(source.changed_lines(baseline, text))
        if lines > 0:
            found.append((key, lines))
    return found


def _counted(paths: Iterable[Path]) -> list[Path]:
    return [path for path in paths if _counts(path)]


def _disk(path: Path) -> str:
    return repo.text(path) or ""


def _counts(path: Path) -> bool:
    """Whether the file is a Python source file inside a repository, not a test file."""
    top = repo.containing(path.parent)
    return path.suffix == ".py" and top is not None and not source.is_test(path.relative_to(top))
