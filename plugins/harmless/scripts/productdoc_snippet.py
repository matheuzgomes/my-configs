"""Prints a code fence copied from git, with its title and link, ready to paste into a productdoc page."""

import re
import subprocess
import sys
import textwrap
from pathlib import Path

WORKTREE: str = "WORKTREE"
LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".ts": "ts",
    ".tsx": "tsx",
    ".js": "js",
    ".mjs": "js",
    ".sh": "sh",
    ".json": "json",
    ".md": "md",
}
DIFF_ARGC: int = 2
SOURCE_ARGC: tuple[int, int] = (4, 5)
HUNK: re.Pattern[str] = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
ARGUMENT_COUNTS: frozenset[int] = frozenset({DIFF_ARGC, *SOURCE_ARGC})
USAGE: str = "usage: productdoc.sh snippet <rev> <path> <start> <end> [<highlight>] | <base>..<head> <path>"


class SnippetError(Exception):
    """A request the repository cannot answer; its message is shown to the user."""


def git(root: Path, *args: str) -> str:
    """Runs git with the given arguments in root and returns its stdout, raising SnippetError with its stderr on failure."""
    done: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], cwd=root, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SnippetError(done.stderr.strip())
    return done.stdout


def _short(root: Path, rev: str) -> str:
    """Returns the 7-character sha of the commit a revision names."""
    sha: str = git(root, "rev-parse", "--short=7", f"{rev}^{{commit}}")
    return sha.strip()


def _read(root: Path, rev: str, path: str) -> str | None:
    """Returns the text of path at rev, read from disk for WORKTREE, or None when the path is absent there."""
    if rev == WORKTREE:
        try:
            return (root / path).read_text(encoding="utf-8")
        except OSError:
            return None
    try:
        return git(root, "show", f"{rev}:{path}")
    except SnippetError:
        return None


def _source_labels(root: Path, rev: str, path: str, start: int, end: int) -> tuple[str, str]:
    """Returns the title text inside the brackets and the link line for lines start..end of path at rev."""
    if rev == WORKTREE:
        return f"{path} no working tree, linhas {start} a {end}", f"- [[{path}#L{start}-L{end}]]"
    sha: str = _short(root, rev)
    return f"{path} em {sha}, linhas {start} a {end}", f"- [[{sha}:{path}#L{start}-L{end}]]"


def source_fence(root: Path, rev: str, path: str, lines: tuple[int, int], highlight: str | None = None) -> str:
    """Returns the fence for lines start..end of path at rev, dedented, with its title and link."""
    start, end = lines
    text: str | None = _read(root, rev, path)
    if text is None:
        raise SnippetError(f"{path} does not exist at {rev}")
    lines: list[str] = text.splitlines()
    if end > len(lines):
        raise SnippetError(f"{path} has {len(lines)} lines at {rev}")
    dedented: str = textwrap.dedent("\n".join(lines[start - 1 : end]))
    code: str = "\n".join(line.rstrip() for line in dedented.splitlines())
    language: str = LANGUAGES.get(Path(path).suffix, "text")
    tail, link = _source_labels(root, rev, path, start, end)
    title: str = f"```{language} [{tail}]"
    if highlight is not None:
        title += f" {{{highlight}}}"
    return f"{title}\n{code}\n```\n\n{link}\n"


def _revs(base: str, head: str) -> list[str]:
    """Lists the revisions a diff compares, leaving the working tree out of git's arguments."""
    return [base] if head == WORKTREE else [base, head]


def _refuse_rename(root: Path, base: str, head: str, path: str) -> None:
    """Raises SnippetError when git sees path renamed between base and head, since its hunks would not follow the file."""
    listing: str = git(root, "diff", "-M", "--name-status", *_revs(base, head))
    for line in listing.splitlines():
        fields: list[str] = line.split("\t")
        if fields[0].startswith("R") and path in fields[1:]:
            raise SnippetError("renamed path: run snippet on each side")


def _hunk_numbers(match: re.Match[str]) -> tuple[int, int, int, int]:
    """Reads the start and count of both sides of a hunk header, a missing count meaning one."""
    groups: tuple[str, str | None, str, str | None] = match.groups()
    old_start, old_count, new_start, new_count = groups
    return int(old_start), int(old_count or 1), int(new_start), int(new_count or 1)


def _hunk_link(match: re.Match[str], path: str, head_ref: str, base_ref: str, *, deleted: bool) -> str:
    """Links the lines a hunk covers on the head side, falling back to the base side for a deleted file."""
    old_start, old_count, new_start, new_count = _hunk_numbers(match)
    if new_count > 0:
        return f"- [[{head_ref}{path}#L{new_start}-L{new_start + new_count - 1}]]"
    if not deleted:
        return f"- [[{head_ref}{path}#L{max(new_start, 1)}]]"
    return f"- [[{base_ref}{path}#L{old_start}-L{old_start + old_count - 1}]]"


def diff_fence(root: Path, base: str, head: str, path: str) -> str:
    """Returns the diff fence of path between base and head, with one link per hunk."""
    _refuse_rename(root, base, head, path)
    base_sha: str = _short(root, base)
    head_label: str = WORKTREE
    head_ref: str = ""
    if head != WORKTREE:
        head_label = _short(root, head)
        head_ref = f"{head_label}:"
    deleted: bool = _read(root, head, path) is None
    diff: str = git(root, "diff", "--no-color", "--no-ext-diff", *_revs(base, head), "--", path)
    lines: list[str] = diff.splitlines()
    first: int = next((index for index, line in enumerate(lines) if line.startswith("@@")), len(lines))
    hunks: list[str] = lines[first:]
    headers: list[re.Match[str]] = [match for line in hunks if (match := HUNK.match(line))]
    links: list[str] = [_hunk_link(match, path, head_ref, f"{base_sha}:", deleted=deleted) for match in headers]
    return f"```diff:{path} [{base_sha}..{head_label}]\n" + "\n".join(hunks) + "\n```\n\n" + "\n".join(links) + "\n"


def _line_number(text: str) -> int:
    """Reads a positive line number, or returns 0 when the text is not one."""
    try:
        value: int = int(text)
    except ValueError:
        return 0
    return max(0, value)


def render(root: Path, argv: list[str]) -> str | None:
    """Returns the fence the arguments ask for, or None when they match neither form."""
    if len(argv) == DIFF_ARGC and ".." in argv[0]:
        base, head = argv[0].split("..", 1)
        return diff_fence(root, base, head, argv[1])
    if len(argv) in SOURCE_ARGC:
        start: int = _line_number(argv[2])
        end: int = _line_number(argv[3])
        if 0 < start <= end:
            highlight: str | None = argv[4] if len(argv) == SOURCE_ARGC[1] else None
            return source_fence(root, argv[0], argv[1], (start, end), highlight)
    return None


def main(argv: list[str]) -> int:
    """Prints the fence for the arguments and returns the exit code: 0 printed, 1 refused, 2 bad usage."""
    if len(argv) not in ARGUMENT_COUNTS:
        print(USAGE, file=sys.stderr)
        return 2
    cwd: Path = Path.cwd()
    try:
        root: Path = Path(git(cwd, "rev-parse", "--show-toplevel").strip())
        fence: str | None = render(root, argv)
    except SnippetError as exc:
        print(f"productdoc.sh snippet: {exc}", file=sys.stderr)
        return 1
    if fence is None:
        print(USAGE, file=sys.stderr)
        return 2
    sys.stdout.write(fence)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
