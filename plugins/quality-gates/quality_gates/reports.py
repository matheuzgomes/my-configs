"""The junit and coverage reports every pytest run of a session leaves, which the gate reads instead of the run's output.

The session's shell carries PYTEST_ADDOPTS with --junitxml, so a run writes the report whatever its output
is piped through. When the repository's virtualenv has pytest-cov, the shell also asks for a JSON coverage report
and for the sysmon engine, and the gate reads the lines the session's last run did not execute. A test is named
`classname::name`, as the report gives it. The parser refuses a document type or an entity declaration: a pytest
report has neither.
"""

import json
import shlex
import shutil
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from xml.parsers import expat

from quality_gates import environment as event_environment
from quality_gates import tools
from quality_gates.state import data_folder, safe_name

ENV_FILE = "CLAUDE_ENV_FILE"
CHECK = "the test report (the session's environment file could not be written)"
CASE = "testcase"
FAILING = frozenset({"failure", "error"})
SKIPPED = "skipped"
PASSED = "passed"
FAILED = "failed"
SUITE = "testsuite"
TIMESTAMP = "timestamp"
OPTION = "--junitxml="
FINAL = True
COVERAGE_OPTION = "--cov-report=json:"
COVERAGE_WINDOW_NS = 10 * 1_000_000_000
COVERAGE_OFF_SUFFIX = ".coverage.off"
VENV_LIBS = '"$PWD/.venv/lib" "$PWD/venv/lib"'


class Refused(ValueError):
    """The document declares a type or an entity."""


@dataclass(frozen=True, slots=True)
class Report:
    """One test run: when its report was written, the tests that passed, failed and were skipped in it, and when it started."""

    stamp: int
    passed: frozenset[str]
    failed: frozenset[str]
    skipped: frozenset[str] = frozenset()
    started: float | None = None


@dataclass(slots=True)
class _Collector:
    outcomes: dict[str, str] = field(default_factory=dict)
    current: str = ""
    started: float | None = None

    def start(self, name: str, attributes: dict[str, str]) -> None:
        self._suite(name, attributes)
        if name == CASE:
            self.current = f"{attributes.get('classname', '')}::{attributes.get('name', '')}"
            self.outcomes.setdefault(self.current, PASSED)
        elif self.current and name in FAILING:
            self.outcomes[self.current] = FAILED
        elif self.current and name == SKIPPED and self.outcomes[self.current] == PASSED:
            self.outcomes[self.current] = SKIPPED

    def end(self, name: str) -> None:
        if name == CASE:
            self.current = ""

    def _suite(self, name: str, attributes: dict[str, str]) -> None:
        if name == SUITE and self.started is None and TIMESTAMP in attributes:
            self.started = _moment(attributes[TIMESTAMP])


def _moment(value: str) -> float | None:
    """The moment an ISO timestamp names in seconds since the epoch, or None when it cannot be read."""
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def path_for(session_id: str) -> Path:
    """Where the session's pytest runs write their report."""
    return data_folder() / "reports" / f"{safe_name(session_id)}.xml"


def run_path_for(session_id: str, key: str) -> Path:
    """Where the copy of the session's run report for the repository key lives."""
    return data_folder() / "reports" / f"{safe_name(session_id)}--{safe_name(key)}.xml"


def keep(session_id: str, key: str) -> None:
    """Copy the session's report to the repository key's copy, which keeps its modification time; a copy that fails leaves the run without a report."""
    with suppress(OSError):
        shutil.copy2(path_for(session_id), run_path_for(session_id, key))


def coverage_path_for(session_id: str) -> Path:
    """Where the session's pytest runs write their coverage report."""
    return data_folder() / "reports" / f"{safe_name(session_id)}.coverage.json"


def coverage_stamp(session_id: str) -> int | None:
    """The modification time of the session's coverage report, or None when there is none."""
    try:
        return coverage_path_for(session_id).stat().st_mtime_ns
    except OSError:
        return None


def session_coverage(session_id: str, stamp: int | None) -> dict[str, set[int]] | None:
    """Per file, the lines the session's last pytest run did not execute, when the coverage report on disk is the one stamped `stamp`; None otherwise or when it cannot be read."""
    if stamp is None:
        return None
    path = coverage_path_for(session_id)
    try:
        if path.stat().st_mtime_ns != stamp:
            return None
        files = json.loads(path.read_bytes())["files"]
        return {name: set(entry["missing_lines"]) for name, entry in files.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def coverage_data_path_for(session_id: str) -> Path:
    """Where the session's pytest runs write their coverage data, kept out of the repository."""
    return data_folder() / "reports" / f"{safe_name(session_id)}.coverage"


def coverage_off_path(session_id: str) -> Path:
    """The marker that turns the coverage options off for the session, once a pytest run refused them."""
    return data_folder() / "reports" / f"{safe_name(session_id)}{COVERAGE_OFF_SUFFIX}"


def coverage_off(session_id: str) -> None:
    """Record that the session's pytest has no pytest-cov, so the coverage options are no longer added."""
    path = coverage_off_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def export_line(session_id: str) -> str:
    """The shell lines that make every pytest run of the session write the junit report, and the coverage report when the repository's virtualenv has pytest-cov on Python 3.12 or later, unless these are already asked for or the session turned them off."""
    option = shlex.quote(f"{OPTION}{path_for(session_id)}")
    coverage = shlex.quote(f"{COVERAGE_OPTION}{coverage_path_for(session_id)}")
    data = shlex.quote(str(coverage_data_path_for(session_id)))
    off = shlex.quote(str(coverage_off_path(session_id)))
    return (
        f'case "${{PYTEST_ADDOPTS:-}}" in *{OPTION}*) ;; *) export PYTEST_ADDOPTS="${{PYTEST_ADDOPTS:-}} {option}" ;; esac\n'
        f'case "${{PYTEST_ADDOPTS:-}}" in *{COVERAGE_OPTION}*) ;; *) if [ ! -e {off} ] && [ -n "$(find {VENV_LIBS} -maxdepth 3 -type d -name pytest_cov -print -quit 2>/dev/null)" ] && [ -n "$(find {VENV_LIBS} -maxdepth 1 -type d -name \'python3.1[2-9]\' -print -quit 2>/dev/null)" ]; then export PYTEST_ADDOPTS="${{PYTEST_ADDOPTS:-}} --cov {coverage}" COVERAGE_CORE="${{COVERAGE_CORE:-sysmon}}" COVERAGE_FILE={data}; fi ;; esac\n'
    )


def announce(payload: dict) -> None:
    """Make the session's pytest runs write the report, when the event is a session start that offers an environment file."""
    target = event_environment.get(ENV_FILE)
    if payload.get("hook_event_name", "SessionStart") != "SessionStart" or not target:
        return
    try:
        with Path(target).open("ab") as environment:
            environment.write(export_line(payload.get("session_id", "")).encode())
    except OSError:
        tools.skip(CHECK)


def read(path: Path) -> Report | None:
    """The report at the path, or None when it is missing or is not a junit report."""
    try:
        stamp = path.stat().st_mtime_ns
        data = path.read_bytes()
    except OSError:
        return None
    outcomes = _outcomes(data)
    if outcomes is None:
        return None
    return Report(stamp, _named(outcomes, PASSED), _named(outcomes, FAILED), _named(outcomes, SKIPPED), _started(data))


def fresh(session_id: str, stamp: int | None) -> Report | None:
    """The session's report when a run wrote it after the one stamped `stamp`; the file is not read otherwise."""
    path = path_for(session_id)
    try:
        current = path.stat().st_mtime_ns
    except OSError:
        return None
    return None if current == stamp else read(path)


def overlay(under: Report, over: Report) -> Report:
    """One report from two: a case keeps its outcome in `over` when `over` has it, else its outcome in `under`. The stamp and the start are `over`'s."""
    covered = over.passed | over.failed | over.skipped
    return Report(
        over.stamp,
        over.passed | _uncovered(under.passed, covered),
        over.failed | _uncovered(under.failed, covered),
        over.skipped | _uncovered(under.skipped, covered),
        over.started,
    )


def _uncovered(cases: frozenset[str], covered: frozenset[str]) -> frozenset[str]:
    return frozenset(case for case in cases if case not in covered)


def _named(outcomes: dict[str, str], outcome: str) -> frozenset[str]:
    return frozenset(case for case, found in outcomes.items() if found == outcome)


def _refuse(*_declaration: object) -> None:
    raise Refused


_REFUSED = {"StartDoctypeDeclHandler": _refuse}


def _walk(data: bytes, collector: _Collector) -> bool:
    parser = expat.ParserCreate()
    parser.StartElementHandler = collector.start
    parser.EndElementHandler = collector.end
    for name, handler in _REFUSED.items():
        setattr(parser, name, handler)
    try:
        parser.Parse(data, FINAL)
    except (expat.ExpatError, Refused):
        return False
    return True


def _outcomes(data: bytes) -> dict[str, str] | None:
    collector = _Collector()
    return collector.outcomes if _walk(data, collector) else None


def _started(data: bytes) -> float | None:
    collector = _Collector()
    _walk(data, collector)
    return collector.started
