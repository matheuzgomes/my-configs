"""The cases that already failed before the session, read from a run of their files on a copy of the base.

The base is the repository as HEAD has it with the session's changes taken back out: the files on disk,
the git-ignored files and folders (except caches, virtualenvs and build output), the tracked files the
session deleted and the tracked non-Python files the session changed, both restored from HEAD, and the
original text of every Python file the session changed. A case that fails there was failing before the
session started. When the base run leaves no report because one of its conftest.py files cannot be imported, the cases in that conftest's folder and below already failed before the session.
"""

import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Sequence, Set
from pathlib import Path

from quality_gates import environment as event_environment
from quality_gates import repo, reports, tools

VENVS = (".venv", "venv")
LEFT_OUT = frozenset({".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".hypothesis", ".complexipy_cache", ".tox", ".nox", ".git", "dist", "build"})
TIMEOUT = 120
GIT_TIMEOUT = 20
MAX_UNABLE = 2
MAX_FILES = 40
MAX_IGNORED = 2000
BASE_REPORT = "report.xml"
CHECK = "the base run of the failing tests"
LISTED = ("ls-files", "-z", "--cached", "--others", "--exclude-standard")
TRACKED = ("ls-files", "-z", "--cached")
IGNORED_LISTED = ("ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory")
CHANGED = ("diff", "--name-only", "-z", "--relative", "HEAD")
HEAD_LIST = ("ls-tree", "-r", "-z", "--name-only", "HEAD")
DROPPED = ("PYTEST_ADDOPTS", "PYTHONPATH")
MAXFAIL = "--maxfail=0"
UNLOADED_CONFTEST = re.compile(r"^ImportError while loading conftest '(?P<path>[^']+)'", re.MULTILINE)


class TooManyIgnoredError(Exception):
    """The base would copy more git-ignored files than MAX_IGNORED allows."""


def known(top: Path) -> frozenset[str]:
    """Repository-relative posix names of every file in the working tree (tracked, or untracked and not ignored) or in HEAD."""
    return frozenset(_names(top, *LISTED) | _names(top, *HEAD_LIST))


def file_of(names: Set[str], case: str) -> str | None:
    """The test file a report case comes from, or None.

    The classname's prefixes match a name from the repository root first. Failing that, they match the end of a name, so a run from a subfolder still finds its file, but only when exactly one name ends that way.
    A collection error has no classname: its dotted module path is the name part, and it is matched the same way.
    """
    classname, _, name = case.partition("::")
    parts = (classname or name).split(".")
    return _exact(names, parts) or _suffixed(names, parts)


def _candidates(parts: list[str]) -> list[str]:
    return ["/".join(parts[:end]) + ".py" for end in range(len(parts), 0, -1)]


def _exact(names: Set[str], parts: list[str]) -> str | None:
    for candidate in _candidates(parts):
        if candidate in names:
            return candidate
    return None


def _suffixed(names: Set[str], parts: list[str]) -> str | None:
    for candidate in _candidates(parts):
        found = [name for name in names if name.endswith("/" + candidate)]
        if found:
            return found[0] if len(found) == 1 else None
    return None


def old_failures(top: Path, cases: set[str], originals: dict[str, str], cache: dict[str, bool], unable: dict[str, int]) -> set[str] | None:
    """The cases that already failed before the session, or None when the base cannot be run.

    The base runs for the cases not in `cache`. Once `unable` counts MAX_UNABLE base runs of `top` that gave no answers, the
    base is not run again and the check is skipped. Each base run that gives no answers adds one to `unable[str(top)]`.
    """
    missing = sorted(case for case in cases if case not in cache)
    if missing:
        if unable.get(str(top), 0) >= MAX_UNABLE:
            tools.skip(CHECK)
            return None
        answers = _base_answers(top, missing, originals)
        if answers is None:
            unable[str(top)] = unable.get(str(top), 0) + 1
            tools.skip(CHECK)
            return None
        cache.update(answers)
    return {case for case in cases if cache[case]}


def _base_answers(top: Path, cases: list[str], originals: dict[str, str]) -> dict[str, bool] | None:
    python = interpreter(top)
    plan = _plan(top, cases)
    if python is None or plan is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder) / "base"
        report = Path(folder) / BASE_REPORT
        try:
            _populate(top, base, originals)
        except (OSError, TooManyIgnoredError):
            return None
        present = [name for name in sorted(set(plan.values())) if (base / name).is_file()]
        if not present:
            return dict.fromkeys(cases, False)
        run = _run_pytest(python, base, report, present)
        if run is None:
            return None
        result = reports.read(report)
        if result is None:
            return _unloaded_conftest(run.stderr, base, cases, plan)
        return _answers(result, base, cases, plan)


def _answers(result: reports.Report, base: Path, cases: list[str], plan: dict[str, str]) -> dict[str, bool] | None:
    answers = {case: _answer(result, base, case, plan[case]) for case in cases}
    if any(answer is None for answer in answers.values()):
        return None
    return {case: bool(answer) for case, answer in answers.items()}


def _unloaded_conftest(stderr: str, base: Path, cases: list[str], plan: dict[str, str]) -> dict[str, bool] | None:
    folder = _broken_folder(stderr, base)
    if folder is None:
        return None
    prefix = f"{folder}/" if folder else ""
    if all(plan[case].startswith(prefix) for case in cases):
        return dict.fromkeys(cases, True)
    return None


def _broken_folder(stderr: str, base: Path) -> str | None:
    match = UNLOADED_CONFTEST.search(stderr)
    if match is None:
        return None
    root = base.resolve()
    folder = Path(match["path"]).resolve().parent
    if not folder.is_relative_to(root):
        return None
    return "/".join(folder.relative_to(root).parts)


def _answer(result: reports.Report, base: Path, case: str, name: str) -> bool | None:
    if _failed(result, case, name):
        return True
    if case in result.passed or not _defined(base, name, case):
        return False
    return None


def _failed(result: reports.Report, case: str, name: str) -> bool:
    return case in result.failed or _collection(name) in result.failed


def _defined(base: Path, name: str, case: str) -> bool:
    path = base / name
    if not path.is_file():
        return False
    function = case.partition("::")[2].partition("[")[0]
    pattern = rf"^[ \t]*(?:async )?def {re.escape(function)}\("
    return re.search(pattern, path.read_bytes().decode(errors="replace").replace("\r", "\n"), re.MULTILINE) is not None


def _collection(name: str) -> str:
    return "::" + name.removesuffix(".py").replace("/", ".")


def _worktree_git(top: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(top), *args],
            env=event_environment.snapshot(),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()


def _main_counterpart(top: Path) -> Path | None:
    checkout = repo.containing(top)
    if checkout is None or not (checkout / ".git").is_file():
        return None
    common = _worktree_git(top, "rev-parse", "--path-format=absolute", "--git-common-dir")
    root = _worktree_git(top, "rev-parse", "--show-toplevel")
    if common is None or root is None:
        return None
    main = Path(common).parent.resolve()
    worktree = Path(root).resolve()
    if main == worktree:
        return None
    return main / top.resolve().relative_to(worktree)


def _counterpart_folders(top: Path) -> Iterator[Path]:
    counterpart: Path | None = _main_counterpart(top)
    if counterpart is not None:
        yield from (counterpart / name for name in VENVS)


def virtualenv_folders(top: Path) -> Iterator[Path]:
    """The folders that may hold the repository's virtualenv: its own first, then the main checkout's at the same place when `top` is a linked worktree; git is asked only when the generator gets that far."""
    yield from (top / name for name in VENVS)
    yield from _counterpart_folders(top)


def interpreter(top: Path) -> Path | None:
    """The Python of the repository's virtualenv (`.venv` or `venv`), or None when there is none."""
    for folder in virtualenv_folders(top):
        python = folder / "bin" / "python"
        if python.is_file():
            return python
    return None


def _plan(top: Path, cases: list[str]) -> dict[str, str] | None:
    names = known(top)
    plan = {case: file_of(names, case) for case in cases}
    found = set(plan.values())
    if None in found or len(found) > MAX_FILES:
        return None
    return {case: name for case, name in plan.items() if name is not None}


def snapshot(top: Path, target: Path) -> None:
    """Copy the repository as it is on disk into `target`: the working files and the git-ignored files, nothing restored."""
    target.mkdir(parents=True, exist_ok=True)
    _copy_working_files(top, target)
    _copy_ignored(top, target)


def _populate(top: Path, base: Path, originals: dict[str, str]) -> None:
    snapshot(top, base)
    _restore_deleted(top, base)
    _restore_changed(top, base)
    _put_back(top, base, originals)


def _copy_working_files(top: Path, base: Path) -> None:
    for name in _names(top, *LISTED):
        if _wanted(name) and (top / name).is_file():
            _copy(top / name, base / name)


def _copy_ignored(top: Path, base: Path) -> None:
    names: list[str] = []
    for name in _ignored_files(top):
        if len(names) == MAX_IGNORED:
            raise TooManyIgnoredError
        names.append(name)
    for name in names:
        _copy(top / name, base / name)


def _ignored_files(top: Path) -> Iterator[str]:
    for entry in sorted(_names(top, *IGNORED_LISTED)):
        if _left_out(entry):
            continue
        if entry.endswith("/"):
            yield from _folder_files(top, entry)
        elif (top / entry).is_file():
            yield entry


def _folder_files(top: Path, folder: str) -> Iterator[str]:
    for root, dirs, files in os.walk(top / folder):
        dirs[:] = [name for name in dirs if not _left_out(name)]
        for name in files:
            if not _left_out(name):
                yield Path(root, name).relative_to(top).as_posix()


def _left_out(name: str) -> bool:
    parts = name.split("/")
    return any(part in LEFT_OUT or part.endswith(".egg-info") for part in parts)


def _restore_deleted(top: Path, base: Path) -> None:
    for name in _names(top, *TRACKED):
        if _wanted(name) and not (top / name).exists():
            _restore(top, base, name)


def _restore_changed(top: Path, base: Path) -> None:
    for name in _names(top, *CHANGED):
        if _wanted(name) and not name.endswith(".py"):
            _restore(top, base, name)


def _wanted(name: str) -> bool:
    return name.partition("/")[0] not in VENVS


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _restore(top: Path, base: Path, name: str) -> None:
    shown = _git(top, "show", f"HEAD:./{name}")
    if shown.returncode == 0:
        _write(base / name, shown.stdout)


def _put_back(top: Path, base: Path, originals: dict[str, str]) -> None:
    head = _names(top, *HEAD_LIST)
    for path_text, text in originals.items():
        path = Path(path_text)
        if not path.is_relative_to(top):
            continue
        name = path.relative_to(top).as_posix()
        if not text and name not in head:
            (base / name).unlink(missing_ok=True)
        else:
            _write(base / name, text.encode())


def _write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def run_tests(python: Path, folder: Path, report: Path, arguments: Sequence[str], timeout: float = TIMEOUT) -> reports.Report | None:
    """Run pytest with the arguments inside `folder` and return the junit report it wrote, or None when the run could not start, timed out or left no report."""
    if _run_pytest(python, folder, report, arguments, timeout) is None:
        return None
    return reports.read(report)


def _run_pytest(python: Path, folder: Path, report: Path, arguments: Sequence[str], timeout: float = TIMEOUT) -> subprocess.CompletedProcess[str] | None:
    limit = tools.limit(timeout)
    if limit is None:
        return None
    command = [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", MAXFAIL, f"{reports.OPTION}{report}", *arguments]
    try:
        return subprocess.run(command, cwd=folder, capture_output=True, errors="replace", env=environment(folder), timeout=limit)
    except (OSError, subprocess.TimeoutExpired):
        return None


def environment(base: Path) -> dict[str, str]:
    """The process environment for a run in `base`: inherited variables minus the dropped ones, with PYTHONPATH set to the base's roots."""
    variables = {key: value for key, value in event_environment.snapshot().items() if key not in DROPPED}
    variables["PYTHONPATH"] = os.pathsep.join(str(root) for root in _roots(base))
    return variables


def _roots(base: Path) -> list[Path]:
    source = base / "src"
    return [source, base] if source.is_dir() else [base]


def _names(top: Path, *arguments: str) -> set[str]:
    done = _git(top, *arguments)
    if done.returncode != 0:
        return set()
    return {os.fsdecode(name) for name in done.stdout.split(b"\0") if name}


def _git(top: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(top), *arguments], capture_output=True, env=event_environment.snapshot())
