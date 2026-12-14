"""What a session has changed and how its stops went, kept under the plugin's data folder."""

import fcntl
import json
import os
import re
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from quality_gates import environment, repo

MAIN = "main"
UNSAFE = re.compile(r"[^A-Za-z0-9_-]")
SESSION_SUFFIXES = (".json", ".lock", ".tmp")
REPORT_SUFFIXES = (".xml", ".coverage.json", ".coverage.off", ".coverage")
SECONDS_PER_DAY = 86_400


@dataclass
class Session:
    """One Claude Code session's record.

    originals: each edited file's text before the session's first edit to it ("" for a file it created).
    editors: which agents edited each file ("main" for the main thread, otherwise the subagent's id).
    stops: per agent, the blocks without progress so far and the violation keys of the last one.
    released: violation keys let through after the blocks ran out; they never block again.
    review: the last design review: the digest of each changed file it saw, its findings, and the length
        of the main transcript when it ended.
    watched: repositories whose shell changes the session tracks.
    preexisting: the text of each Python file that was already changed when the session first looked at
        its repository.
    pending: per running shell command, the digest of each changed Python file before it ran.
    warned: checks that could not run and that the user was already told about.
    clock: a counter that orders the session's Python changes and test runs.
    settled: the clock at the main chat's last allowed stop; -1 before the first.
    edited: per agent, the clock of its last Python change.
    edited_in: per repository root, as str(root), per agent, the clock of its last Python change in that repository.
    tested: per repository root, as str(root), the last test run: its clock and whether it passed; the key "" holds a run outside every repository, which counts for each one.
    failures: per repository root, as str(root), the tests seen failing in a run after the session's first Python change; the key "" holds a run outside every repository, which counts for each one.
    base: per repository root, per test, whether it already failed before the session.
    base_unable: per repository root, how many base runs could not be made.
    covered: the last coverage check of the changed lines: the key of what it looked at, and what it found.
    checked: the gate's own test run: the key of what it ran for and each case's outcome, or why it gave none.
    turn_texts: per Python source file, its text before the main chat's changes of the current user turn.
    traced: the paths of the files whose hard violations the main chat's stops recorded as pending and that no clean stop has settled yet.
    working: per subagent still working, the time of its last hook event.
    testing: per test command still running in the background, by its tool use id, the time it started.
    """

    originals: dict[str, str] = field(default_factory=dict)
    editors: dict[str, list[str]] = field(default_factory=dict)
    stops: dict[str, dict] = field(default_factory=dict)
    released: list[str] = field(default_factory=list)
    review: dict = field(default_factory=dict)
    watched: list[str] = field(default_factory=list)
    preexisting: dict[str, str] = field(default_factory=dict)
    pending: dict[str, dict[str, str]] = field(default_factory=dict)
    warned: list[str] = field(default_factory=list)
    clock: int = 0
    settled: int = -1
    edited: dict[str, int] = field(default_factory=dict)
    edited_in: dict[str, dict[str, int]] = field(default_factory=dict)
    tested: dict[str, dict] = field(default_factory=dict)
    failures: dict[str, list[str]] = field(default_factory=dict)
    base: dict[str, dict[str, bool]] = field(default_factory=dict)
    base_unable: dict[str, int] = field(default_factory=dict)
    turn_texts: dict[str, str] = field(default_factory=dict)
    traced: list[str] = field(default_factory=list)
    covered: dict = field(default_factory=dict)
    checked: dict = field(default_factory=dict)
    working: dict[str, float] = field(default_factory=dict)
    testing: dict[str, float] = field(default_factory=dict)

    def remember(self, path: str, original: str, agent: str) -> str:
        """Record the edit and return the file's text before the session's first edit."""
        self.originals.setdefault(path, original)
        editors = self.editors.setdefault(path, [])
        if agent not in editors:
            editors.append(agent)
        return self.originals[path]

    def changed_by(self, agent: str, roots: Iterable[str] = ()) -> None:
        """Advance the clock and note it as the agent's last Python change, in each repository root it touched."""
        self.clock += 1
        self.edited[agent] = self.clock
        for root in roots:
            self.edited_in.setdefault(root, {})[agent] = self.clock

    def files_of(self, agent: str) -> dict[str, str]:
        """Original text of the files the agent edited; the main thread answers for every file."""
        return {
            path: original
            for path, original in self.originals.items()
            if agent == MAIN or agent in self.editors.get(path, [])
        }


def data_folder() -> Path:
    """The plugin's persistent data folder."""
    configured = environment.get("CLAUDE_PLUGIN_DATA")
    return Path(configured) if configured else Path.home() / ".claude" / "plugins" / "data" / "quality-gates"


def safe_name(session_id: str) -> str:
    """The session id as a file name: characters outside letters, digits, `_` and `-` replaced, `unknown` when empty."""
    return UNSAFE.sub("_", session_id) or "unknown"


def prune(days: int = 14) -> None:
    """Delete the session, trace and pytest report files whose modification time is older than `days`, one scan per folder."""
    cutoff = time.time() - days * SECONDS_PER_DAY
    _prune_folder(data_folder() / "sessions", SESSION_SUFFIXES, cutoff)
    _prune_folder(data_folder() / "traces", SESSION_SUFFIXES, cutoff)
    _prune_folder(data_folder() / "reports", REPORT_SUFFIXES, cutoff)
    for folder in _subfolders(data_folder() / "dryer"):
        _prune_folder(folder, None, cutoff)


def _subfolders(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            return [Path(entry.path) for entry in entries if not entry.is_symlink() and entry.is_dir()]
    except OSError:
        return []


def _prune_folder(folder: Path, suffixes: tuple[str, ...] | None, cutoff: float) -> None:
    try:
        with os.scandir(folder) as entries:
            stale: list[str] = [
                entry.path
                for entry in entries
                if (suffixes is None or entry.name.endswith(suffixes))
                and not entry.is_symlink()
                and entry.is_file()
                and entry.stat().st_mtime < cutoff
            ]
    except OSError:
        return
    for path in stale:
        with suppress(OSError):
            os.remove(path)


@contextmanager
def session(session_id: str) -> Iterator[Session]:
    """The session's record, locked against parallel hooks, saved on exit."""
    folder = data_folder() / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    name = safe_name(session_id)
    target = folder / f"{name}.json"
    with (folder / f"{name}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        record = _load(target)
        yield record
        staging = target.with_suffix(".tmp")
        staging.write_bytes(json.dumps(asdict(record)).encode())
        staging.replace(target)


SESSION_FIELDS = frozenset(item.name for item in fields(Session))


def _load(target: Path) -> Session:
    try:
        data = json.loads(target.read_bytes())
    except (OSError, ValueError):
        return Session()
    if not isinstance(data, dict):
        return Session()
    return Session(**_known(_migrated(data)))


def _migrated(data: dict) -> dict:
    tested = data.get("tested")
    if isinstance(tested, dict) and "at" in tested:
        data["tested"] = {"": tested}
    if isinstance(data.get("failures"), list):
        data["failures"] = {"": data["failures"]}
    return data


def _known(data: dict) -> dict:
    defaults = Session()
    return {name: value for name, value in data.items() if name in SESSION_FIELDS and isinstance(value, type(getattr(defaults, name)))}


def touches(record: Session, top: Path) -> bool:
    """Whether the session has changed a file of the checkout rooted at `top`, not counting a worktree nested inside it."""
    return any(Path(key).is_relative_to(top) and repo.containing(Path(key).parent) == top for key in record.originals)


def changing(top: Path, since: float) -> set[str]:
    """The file names, without `.json`, of the sessions whose record was saved at or after `since` (a time.time() value) and that changed a file inside `top`."""
    folder = data_folder() / "sessions"
    try:
        with os.scandir(folder) as entries:
            recent: list[os.DirEntry[str]] = [entry for entry in entries if _recent_record(entry, since)]
    except OSError:
        return set()
    return {entry.name.removesuffix(".json") for entry in recent if touches(_load(folder / entry.name), top)}


def _recent_record(entry: os.DirEntry[str], since: float) -> bool:
    return (
        entry.name.endswith(".json")
        and not entry.is_symlink()
        and entry.is_file()
        and entry.stat().st_mtime >= since
    )
