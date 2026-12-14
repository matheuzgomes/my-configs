"""A run of test files on a copy of the working tree, which the stop gates read in place of a run by the agent.

The copy is the repository as it is on disk, so the working tree is never written. One run gives each case's
outcome and, when the repository's virtualenv has pytest-cov, the lines no test executed. A hook process
runs a given list of files of a repository once. A test file from which the run reports no case, but which
pytest deselects under the repository's configuration, is listed as deselected.
"""

import json
import re
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from quality_gates import baseline, environment, reports, tools

TIMEOUT = 60
MAX_TESTS = 40
COPY = "copy"
REPORT = "report.xml"
COLLECT_TIMEOUT = 20
MAX_SILENT = 5
DESELECTED = re.compile(r"\b[1-9]\d* deselected\b")
CORE = "COVERAGE_CORE"
SYSMON = "sysmon"


@dataclass(frozen=True, slots=True)
class Run:
    """One run: the junit report, the test files handed to pytest, per source file the lines no test executed (None when coverage was not measured), and the files of `files` from which no case was reported although pytest deselects a test in them under the repository's configuration."""

    report: reports.Report
    files: tuple[str, ...]
    missing: dict[str, set[int]] | None
    deselected: frozenset[str] = frozenset()


_MEMO: ContextVar[dict[tuple[Path, tuple[str, ...]], Run | None] | None] = ContextVar("memo", default=None)


def available(top: Path) -> bool:
    """Whether the repository has a virtualenv to run tests with."""
    return baseline.interpreter(top) is not None


def measures_coverage(top: Path) -> bool:
    """Whether the repository's virtualenv has pytest-cov."""
    folder: Path | None = next((candidate for candidate in baseline.virtualenv_folders(top) if (candidate / "bin" / "python").is_file()), None)
    return folder is not None and any(path.is_dir() for path in folder.glob("lib/python*/site-packages/pytest_cov"))


def run(top: Path, tests: tuple[str, ...]) -> Run | None:
    """Run the first MAX_TESTS names of `tests` that exist, on a copy of the working tree, once per context until `forget`. None when there is no virtualenv, the copy cannot be made, or pytest times out or leaves no report."""
    memo: dict[tuple[Path, tuple[str, ...]], Run | None] | None = _MEMO.get()
    if memo is None:
        memo = {}
        _MEMO.set(memo)
    key = (top, tests)
    if key not in memo:
        memo[key] = _compute(top, tests)
    return memo[key]


def forget() -> None:
    """Drop the runs memoized in this context, so the next `run` computes again."""
    _MEMO.set(None)


def _compute(top: Path, tests: tuple[str, ...]) -> Run | None:
    python = baseline.interpreter(top)
    if python is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        return _run_in(python, top, Path(folder), tests)


def _run_in(python: Path, top: Path, folder: Path, tests: tuple[str, ...]) -> Run | None:
    copy = folder / COPY
    try:
        baseline.snapshot(top, copy)
    except (OSError, baseline.TooManyIgnoredError):
        return None
    present = tuple(name for name in tests[:MAX_TESTS] if (copy / name).is_file())
    if not present:
        return Run(reports.Report(0, frozenset(), frozenset()), (), None)
    coverage_json = folder / "coverage.json"
    options = _options(top, coverage_json)
    with _sysmon(measured=bool(options)):
        report = baseline.run_tests(python, copy, folder / REPORT, [*options, *present], TIMEOUT)
    if report is None:
        return None
    return Run(report, present, _missing(coverage_json) if options else None, _deselected(top, python, copy, present, report))


@contextmanager
def _sysmon(*, measured: bool) -> Iterator[None]:
    """Run the block with COVERAGE_CORE set to sysmon when coverage is measured and the variable is unset, else unchanged."""
    if not measured or environment.get(CORE) is not None:
        yield
        return
    with environment.use(environment.snapshot() | {CORE: SYSMON}, str(environment.cwd({}))):
        yield


def _options(top: Path, coverage_json: Path) -> tuple[str, ...]:
    if not measures_coverage(top):
        return ()
    return ("--cov", "--cov-report=", f"--cov-report=json:{coverage_json}", "--cov-fail-under=0")


def _missing(coverage_json: Path) -> dict[str, set[int]] | None:
    try:
        files = json.loads(coverage_json.read_bytes())["files"]
        return {name: set(entry["missing_lines"]) for name, entry in files.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _deselected(top: Path, python: Path, copy: Path, present: tuple[str, ...], report: reports.Report) -> frozenset[str]:
    names = baseline.known(top)
    covered = {baseline.file_of(names, case) for case in report.passed | report.failed | report.skipped}
    silent = [name for name in present if name not in covered][:MAX_SILENT]
    return frozenset(name for name in silent if _is_deselected(python, copy, name))


def _is_deselected(python: Path, copy: Path, name: str) -> bool:
    limit = tools.limit(COLLECT_TIMEOUT)
    if limit is None:
        return False
    command = [str(python), "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", name]
    try:
        done = subprocess.run(command, cwd=copy, capture_output=True, errors="replace", env=baseline.environment(copy), timeout=limit)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return DESELECTED.search(done.stdout) is not None
