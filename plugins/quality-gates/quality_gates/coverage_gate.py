"""The changed source lines that no test of the session's test files executed.

The test files run with coverage on a copy of the repository, so the working tree is never written. A changed
line that coverage reports as missing is owed a test; a changed module that no test imported is owed one as well.
"""

from pathlib import Path

from quality_gates import source, tools, working_run
from quality_gates.violation import Violation

RULE = "tests-uncovered"
MESSAGE = "lines {lines} ran in no test: cover them with a test of the behaviour, or say in the reply why they cannot be tested"
UNIMPORTED = "no test imported this file: cover what you changed with a test of the behaviour, or say in the reply why it cannot be tested"
CHECK = "the coverage of the changed lines"
UNIMPORTED_ANCHOR = "unimported"
MINOR_LINES = 2
MINOR_TOTAL = 6

type Change = tuple[Path, str, str]


def is_minor(violation: Violation) -> bool:
    """Whether the violation is a coverage gap of at most MINOR_LINES lines in a file some test imported."""
    return violation.rule == RULE and violation.anchor != UNIMPORTED_ANCHOR and _count(violation.anchor) <= MINOR_LINES


def minor(violations: list[Violation]) -> list[Violation]:
    """The gaps small enough to note without a block: each at most MINOR_LINES lines, together at most MINOR_TOTAL; none when together they are more."""
    small = [violation for violation in violations if is_minor(violation)]
    return small if sum(_count(violation.anchor) for violation in small) <= MINOR_TOTAL else []


def _count(anchor: str) -> int:
    return int(anchor.split()[0])


def owed(top: Path, changes: list[Change], tests: list[str], measured: dict[str, set[int]] | None = None) -> list[Violation] | None:
    """Changed source lines that no test of `tests` executed, or None when coverage cannot be measured.

    `measured` is the session's own coverage: when one of its files is a changed source file or one of `tests`, the
    gate judges with it and runs nothing. Otherwise the gate runs `tests` itself on a copy of the working tree.
    """
    sources = [change for change in changes if _is_source(top, change[0])]
    if not sources or not tests:
        return []
    if measured is not None and _measures(top, sources, tests, measured):
        return _violations(top, sources, measured)
    return _by_run(top, sources, tests)


def _by_run(top: Path, sources: list[Change], tests: list[str]) -> list[Violation] | None:
    if not working_run.available(top) or not working_run.measures_coverage(top):
        return []
    run = working_run.run(top, tuple(tests[: working_run.MAX_TESTS]))
    if run is None or (run.files and run.missing is None):
        tools.skip(CHECK)
        return None
    if not run.files:
        return []
    return _violations(top, sources, run.missing)


def _measures(top: Path, sources: list[Change], tests: list[str], measured: dict[str, set[int]]) -> bool:
    names = {path.relative_to(top).as_posix() for path, _, _ in sources} | set(tests)
    return any(name in names for name in measured)


def _is_source(top: Path, path: Path) -> bool:
    return path.is_relative_to(top) and path.is_file() and not source.is_test(path.relative_to(top))


def _violations(top: Path, sources: list[Change], missing: dict[str, set[int]]) -> list[Violation]:
    found = []
    for path, before, now in sources:
        violation = _violation(path, path.relative_to(top).as_posix(), source.changed_lines(before, now), missing)
        if violation is not None:
            found.append(violation)
    return found


def _violation(path: Path, name: str, changed: frozenset[int], missing: dict[str, set[int]]) -> Violation | None:
    if not changed:
        return None
    if name not in missing:
        return Violation(str(path), 1, RULE, UNIMPORTED, UNIMPORTED_ANCHOR)
    missed = sorted(changed & missing[name])
    if not missed:
        return None
    return Violation(str(path), missed[0], RULE, MESSAGE.format(lines=_ranges(missed)), f"{len(missed)} lines")


def _ranges(lines: list[int]) -> str:
    spans: list[tuple[int, int]] = []
    for line in lines:
        if spans and line == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], line)
        else:
            spans.append((line, line))
    return ", ".join(f"{first}-{last}" if first != last else str(first) for first, last in spans)
