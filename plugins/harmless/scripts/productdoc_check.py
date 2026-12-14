"""Checks a productdoc document: validates it through the wrapper, then checks the content of every page."""

import re
import shutil
import subprocess
import sys
import tempfile
from operator import attrgetter
from pathlib import Path

from productdoc_browser import browser_check
from productdoc_fences import (
    WORKTREE_WORDS,
    Fence,
    Problem,
    fence_problems,
    file_lines,
    is_checked,
    read_fences,
)

WRAPPER: Path = Path(__file__).resolve().parent / "productdoc.sh"
LINK: re.Pattern[str] = re.compile(r"\[\[(?:([0-9a-f]{7,40}):)?([^\]#]+)(?:#([^\]]*))?\]\]")
LINE_ANCHOR: re.Pattern[str] = re.compile(r"L(\d+)(?:-L(\d+))?")
EMOJI_RANGES: tuple[tuple[int, int], ...] = ((0x1F000, 0x1FAFF), (0x2600, 0x27BF), (0x2B50, 0x2B55))
PHASE_PAGE: re.Pattern[str] = re.compile(r"\d{2}-.*\.md")
PHASE_HEADING: re.Pattern[str] = re.compile(r"# Fase \d+: ")
SHA: str = r"`?[0-9a-f]{7,40}`?"
STATUS: re.Pattern[str] = re.compile(
    rf"Planejada\.|Em andamento\.|Pronta, sem commit\.|Feita no commit {SHA}\."
    rf"|Feita nos commits {SHA}(, {SHA})* e {SHA}\."
)
INLINE_CODE: re.Pattern[str] = re.compile(r"`[^`\n]*`")
PREVIEW_LANGUAGES: frozenset[str] = frozenset({"flow", "preview"})
ROOT_ARGUMENTS: int = 3


def validate(doc: Path) -> str | None:
    """Runs the wrapper's validate on a document; returns its output when it fails, else None."""
    done: subprocess.CompletedProcess[str] = subprocess.run(
        [str(WRAPPER), "validate", str(doc)], capture_output=True, text=True, check=False
    )
    if done.returncode == 0:
        return None
    return (done.stdout + done.stderr).strip()


def link_problems(page: str, text: str, root: Path) -> list[Problem]:
    """The problems of every `[[…]]` link in a page, checked against git or the working tree."""
    problems: list[Problem] = []
    for number, line in enumerate(text.split("\n"), start=1):
        for match in LINK.finditer(_without_code(line)):
            message: str | None = _link_message(root, match)
            if message is not None:
                problems.append(Problem(page, number, message))
    return problems


def _without_code(text: str) -> str:
    """The text with each inline code span blanked out, since a link inside code is text."""
    return INLINE_CODE.sub(lambda span: " " * len(span.group()), text)


def _link_message(root: Path, match: re.Match[str]) -> str | None:
    """The problem of one link, or None when it points at existing lines."""
    sha: str | None = match.group(1)
    path: str = match.group(2)
    label: str = f"[[{sha}:{path}]]" if sha is not None else f"[[{path}]]"
    where: str = f"at {sha}" if sha is not None else WORKTREE_WORDS
    if sha is not None and not _commit_exists(root, sha):
        return f"{label}: commit {sha} does not exist"
    lines: list[str] | None = file_lines(root, path, sha)
    if lines is None:
        return f"{label}: {path} does not exist {where}"
    last: int | None = _last_line(match.group(3))
    if last is None or last <= len(lines):
        return None
    return f"{label}: line {last} is past the end of {path} ({len(lines)} lines) {where}"


def _commit_exists(root: Path, sha: str) -> bool:
    """Tells whether git knows the commit."""
    done: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=root, capture_output=True, text=True, check=False
    )
    return done.returncode == 0


def _last_line(anchor: str | None) -> int | None:
    """The last line a `L<a>` or `L<a>-L<b>` anchor names, or None for any other anchor."""
    match: re.Match[str] | None = None if anchor is None else LINE_ANCHOR.fullmatch(anchor)
    if match is None:
        return None
    return int(match.group(2) or match.group(1))


def page_problems(page: str, text: str) -> list[Problem]:
    """The problems of a page's own text: emoji, html fences and phase status lines."""
    fences: list[Fence] = read_fences(text)
    lines: list[str] = text.split("\n")
    return (
        _emoji_problems(page, lines, _checked_lines(fences))
        + [Problem(page, fence.line, "html blocks are not allowed") for fence in fences if fence.language == "html"]
        + _status_problems(page, lines)
    )


def _checked_lines(fences: list[Fence]) -> set[int]:
    """The page lines covered by fences that the check compares with git."""
    return {number for fence in fences if is_checked(fence) for number in range(fence.line, fence.line + len(fence.body) + 2)}


def _emoji_problems(page: str, lines: list[str], skipped: set[int]) -> list[Problem]:
    """One problem per emoji character on a line outside the skipped lines."""
    return [
        Problem(page, number, f'emoji on the page: "{char}"')
        for number, line in enumerate(lines, start=1)
        if number not in skipped
        for char in line
        if _is_emoji(char)
    ]


def _is_emoji(char: str) -> bool:
    """Tells whether a character lies in one of the emoji code point ranges."""
    code: int = ord(char)
    return any(low <= code <= high for low, high in EMOJI_RANGES)


def _status_problems(page: str, lines: list[str]) -> list[Problem]:
    """A problem when a phase page's status line is not one of the listed statuses."""
    found: tuple[int, str] | None = _status_line(page, lines)
    if found is None or STATUS.fullmatch(found[1]) is not None:
        return []
    return [Problem(page, found[0], f'status line not in the list: "{found[1]}"')]


def _status_line(page: str, lines: list[str]) -> tuple[int, str] | None:
    """The line number and text of the status line of a phase page, or None for other pages."""
    headings: list[int] = [index for index, line in enumerate(lines) if line.startswith("# ")]
    if PHASE_PAGE.fullmatch(page) is None or not headings or PHASE_HEADING.match(lines[headings[0]]) is None:
        return None
    following: list[int] = [index for index in range(headings[0] + 1, len(lines)) if lines[index].strip()]
    if not following:
        return None
    return following[0] + 1, lines[following[0]]


def _pages(doc: Path) -> list[tuple[str, str]]:
    """The name and text of each markdown page of a document, sorted by name."""
    return [(page.name, page.read_text(encoding="utf-8")) for page in sorted(doc.glob("*.md"))]


def flow_states(doc: Path) -> list[str]:
    """The story names of every flow fence of a document, each once, in order of first appearance."""
    names: list[str] = [name for _, text in _pages(doc) for name in _flow_names(text)]
    return list(dict.fromkeys(names))


def _flow_names(text: str) -> list[str]:
    """The story names written in the flow fences of one page."""
    return [_state_name(line) for fence in read_fences(text) if fence.language == "flow" for line in fence.body if line.strip()]


def _state_name(line: str) -> str:
    """The name after the last `#` of a flow line's text before its first colon."""
    return line.split(":", 1)[0].strip().rsplit("#", 1)[-1]


def check_pages(doc: Path, root: Path) -> list[Problem]:
    """The content problems of every page of a document, in page order and then line order."""
    sections: dict[str, list[Problem]] = {name: _page_problems(name, text, doc, root) for name, text in _pages(doc)}
    if "README.md" not in sections:
        sections["README.md"] = [Problem("README.md", 0, "README.md is missing")]
    return [problem for name in sorted(sections) for problem in sections[name]]


def _page_problems(name: str, text: str, doc: Path, root: Path) -> list[Problem]:
    """All the problems of one page, sorted by line."""
    fences: list[Fence] = read_fences(text)
    sourced: list[Fence] = [fence for fence in fences if fence.language != "html"]
    found: list[Problem] = fence_problems(name, sourced, root) + link_problems(name, text, root) + page_problems(name, text)
    found.extend(_setup_problems(name, fences, doc))
    return sorted(found, key=attrgetter("line"))


def _setup_problems(name: str, fences: list[Fence], doc: Path) -> list[Problem]:
    """A problem at each preview or flow fence when no previews setup exists above the document."""
    if any((directory / ".product-doc" / "previews.json").exists() for directory in [doc, *doc.parents]):
        return []
    return [Problem(name, fence.line, "run productdoc.sh setup") for fence in fences if fence.language in PREVIEW_LANGUAGES]


def clean_build_caches(doc: Path) -> None:
    """Deletes the build caches under .product-doc/.vite whose build output folder is gone."""
    for directory in [doc, *doc.parents]:
        for cache in (directory / ".product-doc" / ".vite").glob("product-doc-previews-*"):
            if not (Path(tempfile.gettempdir()) / cache.name).exists():
                shutil.rmtree(cache)


def _summary(doc: Path) -> str:
    """The one-line summary of a document that has no problems."""
    pages: list[tuple[str, str]] = _pages(doc)
    fences: list[Fence] = [fence for _, text in pages for fence in read_fences(text)]
    checked: int = sum(is_checked(fence) for fence in fences)
    links: int = sum(len(LINK.findall(_without_code(text))) for _, text in pages)
    return f"ok: {len(pages)} pages, {checked} fences, {links} links, {len(flow_states(doc))} states"


def _toplevel(doc: Path) -> Path:
    """The git repository root of the directory that holds the document."""
    done: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=doc, capture_output=True, text=True, check=False
    )
    return Path(done.stdout.strip())


def _arguments(argv: list[str]) -> tuple[Path, Path] | None:
    """The document and repository root named by the arguments, or None when they are malformed."""
    if len(argv) == 1 and argv[0] != "--root":
        doc: Path = Path(argv[0])
        return doc, _toplevel(doc)
    if len(argv) == ROOT_ARGUMENTS and argv[1] == "--root":
        return Path(argv[0]), Path(argv[2])
    return None


def main(argv: list[str]) -> int:
    """Validates the document, prints its content problems and returns the exit code."""
    parsed: tuple[Path, Path] | None = _arguments(argv)
    if parsed is None:
        return 2
    doc, root = parsed
    clean_build_caches(doc)
    error: str | None = validate(doc)
    if error is not None:
        print(error)
        return 1
    problems: list[Problem] = check_pages(doc, root)
    states: list[str] = flow_states(doc)
    if states:
        problems.extend(browser_check(doc, root, states))
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(_summary(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
