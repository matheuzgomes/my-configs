"""Structural duplicates: a function the session changed must not copy another one in the repository.

Pairs that could not share one body without reading worse pass: protocol methods (dunders), a sync
function and its async twin, and functions in separate packages that cannot import each other.
"""

import ast
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from quality_gates import repo, source, state, tools
from quality_gates.violation import Violation

RULE = "duplicate"
THRESHOLD = 0.8
TEST_THRESHOLD = 0.9
MIN_LINES = 6
PAIR = re.compile(r"DUPLICATE score=([0-9.]+)\n\s+(\S+):(\d+)-\d+\n\s+(\S+):(\d+)-\d+")
CLOSEST = 3
MESSAGE = "near-copies {count} {noun}; closest: {closest}{more}: {advice}"
ADVICE = "extract what they share, or make them differ in purpose"
TEST_ADVICE = "merge them into one parametrized test, or make them check different behaviour"
PACKAGE_MARKERS = ("pyproject.toml", "setup.py", "SKILL.md")
CACHE_FOLDER = "dryer"


@dataclass(frozen=True, slots=True)
class Side:
    """One function of a duplicate pair."""

    relative: str
    function: source.Function

    @property
    def label(self) -> str:
        """Where the function is, for the message."""
        return f"{self.relative}:{self.function.start} {self.function.qualname}"


def duplicates(changed: dict[Path, frozenset[int]]) -> list[Violation]:
    """Pairs of near-identical functions where at least one side is a function the session changed."""
    by_root: dict[Path, dict[str, frozenset[int]]] = {}
    for path, lines in changed.items():
        top = repo.root(path)
        by_root.setdefault(top, {})[path.resolve().relative_to(top.resolve()).as_posix()] = lines
    return [violation for top, lines in by_root.items() for violation in _in_repository(top, lines)]


def _in_repository(top: Path, changed: dict[str, frozenset[int]]) -> list[Violation]:
    names = repo.python_files(top) or sorted(changed)
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder)
        _copy(top, names, tree)
        spans = _touched_spans(tree, changed)
        if not spans:
            return []
        report = tools.dryer(tree, spans, THRESHOLD, MIN_LINES, state.data_folder() / CACHE_FOLDER)
        if not report:
            return []
        matches = _matches(report, f"{tree.resolve()}/")
        owners = _owners(tree, {name for match in matches for name in (match[1], match[3])})
    pairs = [
        (score, first, second)
        for score, first, second in _pairs(matches, owners)
        if _package(top, first.relative) == _package(top, second.relative)
    ]
    return _reported(top, pairs, changed)


def _touched_spans(tree: Path, changed: dict[str, frozenset[int]]) -> list[list]:
    return [
        [name, function.start, function.end]
        for name, lines in changed.items()
        for function in _functions(tree, name)
        if function.touches(lines)
    ]


def _functions(tree: Path, name: str) -> list[source.Function]:
    text = repo.text(tree / name)
    return [] if text is None else source.functions(source.parse(text))


def _copy(top: Path, names: list[str], tree: Path) -> None:
    for name in names:
        text = repo.text(top / name)
        if text is None:
            continue
        target = tree / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())


def _matches(report: str, prefix: str) -> list[tuple[float, str, int, str, int]]:
    return [
        (float(score), first.removeprefix(prefix), int(first_line), second.removeprefix(prefix), int(second_line))
        for score, first, first_line, second, second_line in PAIR.findall(report)
    ]


def _owners(tree: Path, names: set[str]) -> dict[str, list[source.Function]]:
    owners = {}
    for name in names:
        text = repo.text(tree / name)
        if text is not None:
            owners[name] = source.functions(source.parse(text))
    return owners


def _pairs(matches: list[tuple[float, str, int, str, int]], owners: dict[str, list[source.Function]]) -> list[tuple[float, Side, Side]]:
    pairs = []
    for score, first_path, first_line, second_path, second_line in matches:
        first = _side(first_path, first_line, owners)
        second = _side(second_path, second_line, owners)
        if first and second and _counts(score, first, second):
            pairs.append((score, first, second))
    return pairs


def _side(relative: str, line: int, owners: dict[str, list[source.Function]]) -> Side | None:
    holding = [function for function in owners.get(relative, []) if function.start <= line <= function.end]
    if not holding:
        return None
    return Side(relative, min(holding, key=lambda function: function.end - function.start))


def _counts(score: float, first: Side, second: Side) -> bool:
    if first == second or _is_boilerplate(first.function.node) or _is_boilerplate(second.function.node):
        return False
    if _is_async(first) != _is_async(second):
        return False
    in_tests = source.is_test(PurePosixPath(first.relative)) or source.is_test(PurePosixPath(second.relative))
    return score >= (TEST_THRESHOLD if in_tests else THRESHOLD)


def _is_boilerplate(node: source.FunctionNode) -> bool:
    if node.name.startswith("__") and node.name.endswith("__"):
        return True
    body = source.body_without_docstring(node)
    return len(body) <= 1 or all(_is_stub(statement) for statement in body)


def _is_async(side: Side) -> bool:
    return isinstance(side.function.node, ast.AsyncFunctionDef)


def _package(top: Path, relative: str) -> PurePosixPath:
    for folder in PurePosixPath(relative).parents:
        if any((top / folder / marker).exists() for marker in PACKAGE_MARKERS):
            return folder
    return PurePosixPath()


def _is_stub(statement: ast.stmt) -> bool:
    if isinstance(statement, ast.Pass | ast.Raise):
        return True
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def _reported(top: Path, pairs: list[tuple[float, Side, Side]], changed: dict[str, frozenset[int]]) -> list[Violation]:
    copies: dict[Side, list[tuple[float, Side]]] = {}
    for score, first, second in pairs:
        for side, other in ((first, second), (second, first)):
            if side.function.touches(changed.get(side.relative, frozenset())):
                copies.setdefault(side, []).append((score, other))
    return [_violation(top, side, found) for side, found in copies.items()]


def _violation(top: Path, side: Side, copies: list[tuple[float, Side]]) -> Violation:
    ranked = sorted(copies, key=lambda copy: (-copy[0], copy[1].relative, copy[1].function.start))
    closest = ", ".join(f"{other.label} ({score:.2f})" for score, other in ranked[:CLOSEST])
    more = f", and {len(ranked) - CLOSEST} more" if len(ranked) > CLOSEST else ""
    advice = TEST_ADVICE if source.is_test(PurePosixPath(side.relative)) else ADVICE
    message = MESSAGE.format(count=len(ranked), noun="function" if len(ranked) == 1 else "functions", closest=closest, more=more, advice=advice)
    return Violation(str(top / side.relative), side.function.start, RULE, message, side.function.qualname)
