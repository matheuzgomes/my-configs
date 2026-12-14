"""The violations a session let through or left open, kept per repository until a pull request is opened."""

import fcntl
import hashlib
import json
import re
import shlex
import subprocess
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from quality_gates import environment, repo
from quality_gates.state import data_folder
from quality_gates.violation import Violation

RELEASED = "released"
PENDING = "pending"
UNCHECKED = "unchecked"
NOT_CHECKED_RULE = "not-checked"
NOTE_LIMIT = 200
DIGEST_LENGTH = 16
UNKNOWN_BRANCH = "HEAD"
ENTRY_KEYS = frozenset(("file", "rule", "anchor", "note", "kind", "branch"))
HEADING = "## Quality gates"
RELEASED_TITLE = "Let through without a fix:"
PENDING_TITLE = "Still open when the session ended:"
UNCHECKED_TITLE = "Not checked:"
COMMAND_START = r"(?:^|[;&|(\n]|\b(?:ba|z)?sh\s+-\w*c\s+[\"'])\s*"
CREATE = re.compile(COMMAND_START + r"gh\s+pr\s+create\b")
EDIT = re.compile(COMMAND_START + r"gh\s+pr\s+edit\b")
CD = re.compile(COMMAND_START + r"cd\s+((?:\"[^\"]*\"|'[^']*'|[^\s;&|()\"'])+)")
PULL_URL = re.compile(r"/pull/\d+")


def record(kind: str, items: list[tuple[Violation, str]]) -> None:
    """Keep each violation, with its note, in the trace of the repository that holds it."""
    grouped: dict[Path, list[dict]] = {}
    for found, note in items:
        top = _top_of(found)
        if top is not None:
            grouped.setdefault(top, []).append(_entry(found, top, kind, note))
    for top, fresh in grouped.items():
        _replace(top, fresh)


def settle(top: Path, judged: set[str]) -> None:
    """Drop the pending, unbound entries of the judged files of this repository: their last stop was clean."""
    if not _read(top):
        return
    with _locked(top) as entries:
        entries[:] = [entry for entry in entries if not _is_settled(entry, judged)]


def unchecked(top: Path, notes: list[str]) -> None:
    """Keep each check that could not run, so the trace of the repository lists it as not checked."""
    fresh: list[dict] = [_entry(Violation(str(top), 1, NOT_CHECKED_RULE, note, note), top, UNCHECKED, note) for note in notes]
    _replace(top, fresh)


def block(top: Path) -> str:
    """The trace of the repository rendered as text, or empty text when it holds nothing for this branch."""
    return _render(_owed(top))


def published(command: str | None, cwd: str | None, output: str, touched: Sequence[Path] = ()) -> None:
    """After `gh pr create` printed the pull request's URL, bind the entries it carried to the current branch."""
    if command is None or CREATE.search(command) is None or PULL_URL.search(output) is None:
        return
    top = _repository(command, cwd, touched)
    if top is None or not _read(top):
        return
    branch = _branch(top)
    with _locked(top) as entries:
        for entry in entries:
            entry["branch"] = entry["branch"] or branch


def _top_of(found: Violation) -> Path | None:
    place = Path(found.path).resolve()
    return repo.containing(place)


def _entry(found: Violation, top: Path, kind: str, note: str) -> dict:
    file, rule, anchor = _location(found, top)
    return {"file": file, "rule": rule, "anchor": anchor, "note": _clean_note(note), "kind": kind, "branch": ""}


def _location(found: Violation, top: Path) -> tuple[str, str, str]:
    return Path(found.path).resolve().relative_to(top).as_posix(), found.rule, found.anchor


def identities(violations: Iterable[Violation], top: Path) -> set[tuple[str, str, str]]:
    """The (file, rule, anchor) of each violation inside the repository, named as the trace names its entries."""
    return {_location(found, top) for found in violations if Path(found.path).resolve().is_relative_to(top)}


def judged_files(names: Iterable[str], top: Path) -> set[str]:
    """The paths, relative to the repository as posix, of the names inside it, plus `.` for the repository itself."""
    judged = {"."}
    for name in names:
        place = Path(name).resolve()
        if place.is_relative_to(top):
            judged.add(place.relative_to(top).as_posix())
    return judged


def forget_fixed(top: Path, present: set[tuple[str, str, str]], judged: set[str]) -> None:
    """Drop the released, unbound entries of the judged files of this repository that no present violation matches."""
    if not _read(top):
        return
    with _locked(top) as entries:
        entries[:] = [entry for entry in entries if not _is_fixed(entry, present, judged)]


def _is_fixed(entry: dict, present: set[tuple[str, str, str]], judged: set[str]) -> bool:
    return entry["kind"] == RELEASED and entry["branch"] == "" and entry["file"] in judged and _identity(entry) not in present


def _clean_note(note: str) -> str:
    plain = note.replace("`", "").replace("$", "")
    return " ".join(plain.split())[:NOTE_LIMIT]


def _identity(entry: dict) -> tuple[str, str, str]:
    return entry["file"], entry["rule"], entry["anchor"]


def _replace(top: Path, fresh: list[dict]) -> None:
    replaced = {_identity(entry) for entry in fresh}
    with _locked(top) as entries:
        entries[:] = [entry for entry in entries if _identity(entry) not in replaced] + fresh


def _is_settled(entry: dict, judged: set[str]) -> bool:
    return entry["kind"] == PENDING and entry["branch"] == "" and entry["file"] in judged


def _owed(top: Path) -> list[dict]:
    entries = _read(top)
    if not entries:
        return []
    branch = _branch(top)
    return [entry for entry in entries if entry["branch"] in {"", branch}]


def _render(owed: list[dict]) -> str:
    if not owed:
        return ""
    ordered = sorted(owed, key=lambda entry: (entry["file"], entry["rule"]))
    sections = [HEADING]
    for kind, title in ((RELEASED, RELEASED_TITLE), (PENDING, PENDING_TITLE), (UNCHECKED, UNCHECKED_TITLE)):
        lines = [_line(entry) for entry in ordered if entry["kind"] == kind]
        if lines:
            sections.append(title)
            sections.extend(lines)
    return "\n".join(sections)


def _line(entry: dict) -> str:
    text = f"- {entry['file']}: {entry['rule']}"
    return f"{text} — {entry['note']}" if entry["note"] else text


def _repository(command: str, cwd: str | None, touched: Sequence[Path]) -> Path | None:
    named = _cd_target(command, _folder(cwd))
    if named is not None and (top := repo.containing(named)) is not None:
        return top
    return repo.containing(_folder(cwd)) or _sole_owing(touched)


def _sole_owing(touched: Sequence[Path]) -> Path | None:
    tops = {repo.containing(path.resolve()) for path in touched}
    owing = [top for top in tops if top is not None and _owed(top)]
    return owing[0] if len(owing) == 1 else None


def _folder(cwd: str | None) -> Path:
    return Path(cwd) if cwd else environment.cwd({})


def command_directory(command: str | None, cwd: Path) -> Path:
    return _cd_target(command, cwd) or cwd


def _cd_target(command: str | None, cwd: Path) -> Path | None:
    if command is None:
        return None
    moves = list(CD.finditer(command, 0, _pull_request_start(command)))
    if not moves:
        return None
    try:
        named = Path(shlex.split(moves[-1].group(1))[0]).expanduser()
        return (cwd / named).resolve()
    except (RuntimeError, ValueError):
        return None


def _pull_request_start(command: str) -> int:
    starts = [match.start() for match in (CREATE.search(command), EDIT.search(command)) if match is not None]
    return min(starts, default=len(command))


def _branch(top: Path) -> str:
    try:
        shown = subprocess.run(
            ["git", "-C", str(top), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            errors="replace",
            env=environment.snapshot(),
        )
    except OSError:
        return UNKNOWN_BRANCH
    name = shown.stdout.strip()
    return name if shown.returncode == 0 and name else UNKNOWN_BRANCH


def _trace_file(top: Path) -> Path:
    digest = hashlib.sha256(str(top.resolve()).encode()).hexdigest()[:DIGEST_LENGTH]
    return data_folder() / "traces" / f"{digest}.json"


def _read(top: Path) -> list[dict]:
    return _load(_trace_file(top))


@contextmanager
def _locked(top: Path) -> Iterator[list[dict]]:
    target = _trace_file(top)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = _load(target)
        yield entries
        staging = target.with_suffix(".tmp")
        staging.write_bytes(json.dumps(entries).encode())
        staging.replace(target)


def _load(target: Path) -> list[dict]:
    try:
        data = json.loads(target.read_bytes())
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, dict) and entry.keys() >= ENTRY_KEYS]
