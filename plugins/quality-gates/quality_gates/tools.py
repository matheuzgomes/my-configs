"""The external analyzers, pinned and run through uvx."""

import json
import secrets
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path

from quality_gates import environment

RUFF = "ruff@0.17.6"
COMPLEXIPY = "complexipy@9.0.0"
DRYER = "git+https://github.com/unclebob/dryer@66ff6d21a42c04afcad89c78a80066176d1294b0"
LANGUAGE_PACK = "tree-sitter-language-pack<2"
DRYER_WITH: tuple[str, ...] = ()
RUFF_CLEAN = 0
RUFF_FOUND = 1
TIMEOUT = 60
DRYER_TIMEOUT = 150
MIN_SECONDS = 1
_COMPLEXIPY_FLAGS: tuple[str, ...] = ("--no-ignore",)
_RUFF_FLAGS: tuple[str, ...] = ("--no-fix", "--ignore-noqa", "--force-exclude", "--output-format", "json")
_DEADLINE: ContextVar[float | None] = ContextVar("deadline", default=None)
_SKIPPED: ContextVar[frozenset[str]] = ContextVar("skipped", default=frozenset())
_PREFIXES: dict[str, Path] = {}


def deadline(seconds: float | None) -> None:
    """Set the time every analyzer call must finish by, `seconds` from now; None clears it."""
    _DEADLINE.set(None if seconds is None else time.monotonic() + seconds)


def skip(name: str) -> None:
    """Note a check that could not run, so the hook says so instead of passing in silence."""
    _SKIPPED.set(_SKIPPED.get() | {name})


def skipped() -> set[str]:
    """The checks that could not run in this hook call."""
    return set(_SKIPPED.get())


def clear_skipped() -> None:
    """Forget the checks noted as skipped in this context."""
    _SKIPPED.set(frozenset())


def _uvx() -> str:
    return shutil.which("uvx") or str(Path.home() / ".local" / "bin" / "uvx")


def limit(timeout: float) -> float | None:
    """The call's timeout capped at the time left before the deadline, or None when too little is left to start."""
    deadline_at = _DEADLINE.get()
    if deadline_at is None:
        return timeout
    left = deadline_at - time.monotonic()
    return None if left < MIN_SECONDS else min(timeout, left)


def _parse(arguments: list[str]) -> tuple[str, str, list[str]]:
    if arguments[0] == "--from":
        return arguments[1], arguments[2], arguments[3:]
    return arguments[0], arguments[0].split("@")[0], arguments[1:]


def _prefix(pin: str) -> Path | None:
    if pin in _PREFIXES:
        return _PREFIXES[pin]
    try:
        done: subprocess.CompletedProcess[str] = subprocess.run(
            [_uvx(), "--from", pin, "python", "-c", "import sys; print(sys.prefix)"],
            env=environment.snapshot(),
            capture_output=True,
            text=True,
            timeout=limit(TIMEOUT) or MIN_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text: str = done.stdout.strip()
    if done.returncode or not text or not Path(text).exists():
        return None
    prefix = Path(text)
    _PREFIXES[pin] = prefix
    return prefix


def _direct(arguments: list[str]) -> list[str] | None:
    pin, executable, rest = _parse(arguments)
    prefix = _prefix(pin)
    if prefix is None:
        return None
    binary = prefix / "bin" / executable
    if not binary.exists():
        return None
    return [str(binary), *rest]


def _launch(command: list[str], cwd: Path, stdin: str | None, timeout: float) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=environment.snapshot(),
            input=stdin,
            capture_output=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None


def _run(arguments: list[str], cwd: Path, stdin: str | None = None, timeout: int = TIMEOUT) -> subprocess.CompletedProcess[str] | None:
    if limit(timeout) is None:
        return None
    direct = _direct(arguments)
    bounded = limit(timeout)
    if bounded is None:
        return None
    if direct is not None:
        try:
            return _launch(direct, cwd, stdin, bounded)
        except OSError:
            _PREFIXES.pop(_parse(arguments)[0], None)
    try:
        return _launch([_uvx(), *arguments], cwd, stdin, bounded)
    except OSError:
        return None


def _is_ruff_row(row: object) -> bool:
    return (
        isinstance(row, dict)
        and isinstance(row.get("code"), str)
        and isinstance(row.get("message"), str)
        and isinstance(row.get("location"), dict)
        and isinstance(row["location"].get("row"), int)
    )


def _is_complexity_row(row: object) -> bool:
    return (
        isinstance(row, dict)
        and isinstance(row.get("path"), str)
        and isinstance(row.get("line_start"), int)
        and isinstance(row.get("complexity"), int)
        and not isinstance(row["complexity"], bool)
    )


def _rows(text: str | bytes, is_row: Callable[[object], bool]) -> list[dict] | None:
    try:
        rows = json.loads(text)
    except ValueError:
        return None
    return rows if isinstance(rows, list) and all(is_row(row) for row in rows) else None


def ruff(path: Path, text: str, config: Path) -> list[dict] | None:
    """Ruff's findings for the text as if it were the file at `path`, or None when ruff cannot run."""
    arguments = [RUFF, "check", *_RUFF_FLAGS]
    arguments += ["--config", str(config), "--stdin-filename", str(path)]
    done = _run(arguments, cwd=config.parent, stdin=text)
    findings = None if done is None or done.returncode not in {RUFF_CLEAN, RUFF_FOUND} else _rows(done.stdout or "[]", _is_ruff_row)
    if findings is None:
        skip("ruff")
    return findings


def complexity(texts: dict[str, str]) -> dict[str, dict[int, int]] | None:
    """Cognitive complexity per function of each named text, keyed by the function's first line."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name, text in texts.items():
            (work / name).write_bytes(text.encode())
        report = work / secrets.token_hex()
        arguments = [COMPLEXIPY, *texts, "--output-format", "json", "--output", str(report)]
        done = _run([*arguments, *_COMPLEXIPY_FLAGS], cwd=work)
        rows = None if done is None or not report.exists() else _rows(report.read_bytes(), _is_complexity_row)
    if rows is None:
        skip("complexipy")
        return None
    measured: dict[str, dict[int, int]] = {name: {} for name in texts}
    for row in rows:
        measured.setdefault(Path(row["path"]).name, {})[row["line_start"]] = row["complexity"]
    return measured


def dryer_request(tree: Path, spans: list[list], threshold: float, min_lines: int, cache: Path) -> dict:
    """The JSON request dryer_pairs.py reads: the tree, spans and cache, with the pin that keys the cache."""
    return {"root": str(tree.resolve()), "threshold": threshold, "min_lines": min_lines, "spans": spans, "cache": str(cache), "pin": DRYER}


def dryer(tree: Path, spans: list[list], threshold: float, min_lines: int, cache: Path) -> str | None:
    """Dryer's text report of the pairs that touch a span, scored over every Python file under `tree` with fingerprints cached in `cache`, or None when it cannot run."""
    request = json.dumps(dryer_request(tree, spans, threshold, min_lines, cache))
    script = str(Path(__file__).with_name("dryer_pairs.py"))
    with tempfile.TemporaryDirectory() as folder:
        arguments = ["--from", DRYER, "--with", LANGUAGE_PACK, *DRYER_WITH, "python", "-I", script]
        done = _run(arguments, cwd=Path(folder), stdin=request, timeout=DRYER_TIMEOUT)
    if done is None or done.returncode != 0:
        skip("dryer")
        return None
    return done.stdout
