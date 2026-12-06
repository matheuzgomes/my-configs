"""Run pytest inside the test process with the arguments, folder and environment a subprocess would get, without its start-up."""

import contextlib
import io
import os
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import pytest
from coverage import Coverage

from quality_gates import baseline, reports, tools

OUTER_NAMES = ("conftest", "test_")


def run_pytest(arguments: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run pytest on `arguments` from `cwd`, as `python -m pytest` would there, and return its exit code and output."""
    output = io.StringIO()
    with _isolated(cwd, env), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = pytest.main([*arguments, "-p", "no:cacheprovider", "-p", "no:unraisableexception"])
    return subprocess.CompletedProcess(["pytest", *arguments], int(code), output.getvalue(), "")


@contextlib.contextmanager
def _isolated(cwd: Path, env: Mapping[str, str] | None) -> Iterator[None]:
    modules = dict(sys.modules)
    path = list(sys.path)
    environ = dict(os.environ)
    folder = os.getcwd()
    measuring = Coverage.current()
    for name in [name for name in modules if name.startswith(OUTER_NAMES)]:
        del sys.modules[name]
    try:
        if env is not None:
            os.environ.clear()
            os.environ.update(env)
        roots = [root for root in os.environ.get("PYTHONPATH", "").split(os.pathsep) if root]
        sys.path[:0] = [*roots, str(cwd)]
        os.chdir(cwd)
        yield
    finally:
        _stop_coverage_above(measuring)
        os.chdir(folder)
        os.environ.clear()
        os.environ.update(environ)
        sys.path[:] = path
        sys.modules.clear()
        sys.modules.update(modules)


def _stop_coverage_above(measuring: Coverage | None) -> None:
    while (started := Coverage.current()) is not None and started is not measuring:
        started.stop()


def gate_pytest(_python: Path, folder: Path, report: Path, arguments: Sequence[str], timeout: float = baseline.TIMEOUT) -> subprocess.CompletedProcess[str] | None:
    """`baseline._run_pytest` run in-process: the same arguments, folder, environment and deadline, without the interpreter `python`."""
    if tools.limit(timeout) is None:
        return None
    options = ["-q", "--continue-on-collection-errors", baseline.MAXFAIL, f"{reports.OPTION}{report}", *arguments]
    return run_pytest(options, folder, baseline.environment(folder))
