"""Checks the code fences of a productdoc page against the files they name in git."""

import re
import subprocess
import textwrap
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

WORKTREE_WORDS: str = "in the working tree"
NO_SOURCE: str = "fence without a source: use productdoc.sh snippet or mark it proposto"
EXEMPT: frozenset[str] = frozenset({"sh", "bash", "console", "services", "mermaid", "callstack", "changes", "flow", "preview"})

WORKTREE: str = "WORKTREE"
DIFF_PREFIX: str = "diff:"
OPENING: re.Pattern[str] = re.compile(r"^ *(`{3,})(.*)$")
BRACKETS: re.Pattern[str] = re.compile(r"\[([^\]]*)\]")
SOURCE_TITLE: re.Pattern[str] = re.compile(r"^(\S+) em ([0-9a-f]{7,40}), linhas (\d+) a (\d+)$")
WORKTREE_TITLE: re.Pattern[str] = re.compile(r"^(\S+) no working tree, linhas (\d+) a (\d+)$")
RANGE_TITLE: re.Pattern[str] = re.compile(r"^(\S+)\.\.(\S+)$")
NOTE_PREFIXES: tuple[str, str] = ("# [!note", "// [!note")


@dataclass(frozen=True)
class Problem:
    """One place where a page's fence disagrees with git or has no source."""

    page: str
    line: int
    message: str

    def __str__(self) -> str:
        """Renders the problem as `page:line: message`."""
        return f"{self.page}:{self.line}: {self.message}"


@dataclass(frozen=True)
class Fence:
    """One fenced code block of a page, with its opening line and body."""

    line: int
    info: str
    language: str
    title: str | None
    body: list[str]


@dataclass(frozen=True)
class _Source:
    """The file, revision and line range a source title names; rev is None for the working tree."""

    path: str
    rev: str | None
    start: int
    end: int


@dataclass(frozen=True)
class _Diff:
    """The file and the base and head revisions a diff range names."""

    path: str
    base: str
    head: str


def read_fences(text: str) -> list[Fence]:
    """Reads every fenced block of a page; an unclosed fence runs to the end of the text."""
    lines: list[str] = text.split("\n")
    fences: list[Fence] = []
    index: int = 0
    while index < len(lines):
        opening: re.Match[str] | None = OPENING.match(lines[index])
        if opening is None:
            index += 1
            continue
        fence, index = _read_fence(lines, index, opening)
        fences.append(fence)
    return fences


def _read_fence(lines: list[str], start: int, opening: re.Match[str]) -> tuple[Fence, int]:
    """Reads the fence opened at lines[start] and returns it with the index of the line after it."""
    ticks: int = len(opening.group(1))
    end: int = start + 1
    while end < len(lines) and not _closes(lines[end], ticks):
        end += 1
    info: str = opening.group(2).strip()
    fence = Fence(line=start + 1, info=info, language=_language(info), title=_title(info), body=lines[start + 1 : end])
    return fence, end + 1


def _closes(line: str, ticks: int) -> bool:
    """Tells whether a line holds only backticks, at least as many as the opening fence."""
    stripped: str = line.strip()
    return len(stripped) >= ticks and stripped.strip("`") == ""


def _language(info: str) -> str:
    """The first word of a fence's info, or an empty string."""
    words: list[str] = info.split()
    return words[0] if words else ""


def _title(info: str) -> str | None:
    """The text inside the first square brackets of a fence's info, or None."""
    match: re.Match[str] | None = BRACKETS.search(info)
    return match.group(1) if match is not None else None


def is_checked(fence: Fence) -> bool:
    """Tells whether a fence names a source or a diff range that the check compares with git."""
    if fence.title is None:
        return False
    return _parse_source(fence.title) is not None or _diff_span(fence) is not None


def fence_problems(page: str, fences: list[Fence], root: Path) -> list[Problem]:
    """The problems of each fence of a page, in page order."""
    problems: list[Problem] = []
    for fence in fences:
        problems.extend(_fence_problems(page, fence, root))
    return problems


def _fence_problems(page: str, fence: Fence, root: Path) -> list[Problem]:
    """The problems of one fence: a source or diff comparison, nothing if exempt, else no source."""
    source: _Source | None = _parse_source(fence.title) if fence.title is not None else None
    if source is not None:
        return _source_problems(page, fence, root, source)
    diff: _Diff | None = _diff_span(fence)
    if diff is not None:
        return _diff_problems(page, fence, root, diff)
    if _is_exempt(fence):
        return []
    return [Problem(page, fence.line, NO_SOURCE)]


def _is_exempt(fence: Fence) -> bool:
    """Tells whether a fence's language is exempt or its title marks the code as proposed."""
    return fence.language in EXEMPT or (fence.title is not None and "proposto" in fence.title)


def _parse_source(title: str) -> _Source | None:
    """Reads a source title naming a git revision or the working tree, or returns None."""
    match: re.Match[str] | None = SOURCE_TITLE.match(title)
    if match is not None:
        return _Source(match.group(1), match.group(2), int(match.group(3)), int(match.group(4)))
    match = WORKTREE_TITLE.match(title)
    if match is not None:
        return _Source(match.group(1), None, int(match.group(2)), int(match.group(3)))
    return None


def _diff_span(fence: Fence) -> _Diff | None:
    """Reads the file and the base..head range of a diff fence, or returns None."""
    if fence.title is None or not fence.language.startswith(DIFF_PREFIX):
        return None
    match: re.Match[str] | None = RANGE_TITLE.match(fence.title)
    if match is None:
        return None
    return _Diff(fence.language.removeprefix(DIFF_PREFIX), match.group(1), match.group(2))


def _label(rev: str | None) -> str:
    """How a message names a revision: `at <rev>`, or the working tree words."""
    return f"at {rev}" if rev is not None else WORKTREE_WORDS


def _revision(name: str) -> str | None:
    """The git revision a title names, or None when it names the working tree."""
    return None if name == WORKTREE else name


def file_lines(root: Path, path: str, rev: str | None) -> list[str] | None:
    """The lines of a file at a revision or on disk, or None when it does not exist there."""
    if rev is None:
        target: Path = root / path
        if not target.is_file():
            return None
        return target.read_text(encoding="utf-8", errors="replace").splitlines()
    done = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=root, capture_output=True, text=True, check=False)
    return done.stdout.splitlines() if done.returncode == 0 else None


def _is_note(line: str) -> bool:
    """Tells whether a body line is a `[!note` annotation, which the check ignores."""
    return line.strip().startswith(NOTE_PREFIXES)


def _dedent(lines: Iterable[str]) -> str:
    """Joins lines without trailing spaces and removes their common indentation."""
    return textwrap.dedent("\n".join(line.rstrip() for line in lines))


def _source_problems(page: str, fence: Fence, root: Path, source: _Source) -> list[Problem]:
    """Compares a fence's body with the lines a source title names."""
    label: str = _label(source.rev)
    lines: list[str] | None = file_lines(root, source.path, source.rev)
    if lines is None:
        return [Problem(page, fence.line, f"{source.path} does not exist {label}")]
    expected: str = _dedent(lines[source.start - 1 : source.end])
    if _dedent(line for line in fence.body if not _is_note(line)) == expected:
        return []
    return [Problem(page, fence.line, f"the fence differs from {source.path} {label}, lines {source.start} to {source.end}")]


def _changed_text(line: str) -> tuple[str, str] | None:
    """The sign and text of a added or removed diff line, or None for context lines."""
    for sign in ("+", "-"):
        if line.startswith(sign) and not line.startswith(sign * 3):
            return sign, line[1:]
    return None


def _changed_lines(body: list[str]) -> list[tuple[int, str, str]]:
    """The index, sign and text of each added or removed line of a diff body."""
    found: list[tuple[int, str, str]] = []
    for index, line in enumerate(body):
        changed: tuple[str, str] | None = _changed_text(line)
        if changed is not None:
            found.append((index, *changed))
    return found


def _diff_problems(page: str, fence: Fence, root: Path, diff: _Diff) -> list[Problem]:
    """Checks that each added line exists at head and each removed line exists at base."""
    base_lines: set[str] = {line.rstrip() for line in file_lines(root, diff.path, _revision(diff.base)) or []}
    head_lines: set[str] = {line.rstrip() for line in file_lines(root, diff.path, _revision(diff.head)) or []}
    sides: dict[str, tuple[set[str], str]] = {"+": (head_lines, diff.head), "-": (base_lines, diff.base)}
    problems: list[Problem] = []
    for index, sign, text in _changed_lines(fence.body):
        side, name = sides[sign]
        if text.rstrip() not in side:
            problems.append(Problem(page, fence.line + index + 1, f'line "{text}" does not exist in {diff.path} at {name}'))
    return problems
