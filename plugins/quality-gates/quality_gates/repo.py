"""Where a file sits: its repository root, the folders between, and their TOML config."""

import functools
import subprocess
import tomllib
from collections.abc import Iterator
from pathlib import Path

from quality_gates import environment

_read_text: functools.partial[str] = functools.partial(Path.read_text, encoding="utf-8")


def ancestors(path: Path) -> Iterator[Path]:
    """Folders from the file's own up to its repository root, inclusive; up to `/` outside a repository."""
    for folder in path.parents:
        yield folder
        if (folder / ".git").exists():
            return


def root(path: Path) -> Path:
    """The repository root, or the file's folder when the file is outside a repository."""
    return next((folder for folder in ancestors(path) if (folder / ".git").exists()), path.parent)


def containing(folder: Path) -> Path | None:
    """The root of the repository that holds the folder, or None outside a repository."""
    return next((place for place in (folder, *folder.parents) if (place / ".git").exists()), None)


def text(path: Path) -> str | None:
    """The file's text, or None when it cannot be read as UTF-8."""
    try:
        return _read_text(path)
    except (OSError, UnicodeDecodeError):
        return None


def in_repository(path: Path) -> bool:
    """Whether the file sits inside a git repository."""
    return any((folder / ".git").exists() for folder in ancestors(path))


def read_toml(path: Path) -> dict:
    """The parsed file, or an empty table when it is missing or invalid."""
    try:
        return tomllib.loads(_read_text(path))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def python_files(top: Path) -> list[str]:
    """Paths, relative to the root, of the tracked and untracked-but-not-ignored Python files."""
    listed = subprocess.run(
        ["git", "-C", str(top), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py"],
        capture_output=True,
        errors="replace",
        env=environment.snapshot(),
    )
    return sorted({name for name in listed.stdout.split("\0") if name}) if listed.returncode == 0 else []


def ignored(path: Path) -> bool:
    """Whether git ignores the file; False when it sits outside a repository or git cannot tell."""
    top = containing(path.parent)
    if top is None:
        return False
    try:
        checked = subprocess.run(
            ["git", "-C", str(top), "check-ignore", "-q", "--", str(path)],
            capture_output=True,
            env=environment.snapshot(),
        )
    except OSError:
        return False
    return checked.returncode == 0


def head_text(path: Path) -> str:
    """The file as the repository's HEAD has it, or empty text."""
    top = root(path)
    relative = path.resolve().relative_to(top.resolve()).as_posix()
    return subprocess.run(
        ["git", "-C", str(top), "show", f"HEAD:{relative}"],
        capture_output=True,
        errors="replace",
        env=environment.snapshot(),
    ).stdout
