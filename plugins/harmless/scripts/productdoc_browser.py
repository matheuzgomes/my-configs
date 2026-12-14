"""The browser part of productdoc.sh check: a viewer for the document, then every flow state run in Chromium."""

import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http import HTTPStatus
from pathlib import Path
from typing import IO, Any

from productdoc_cache import CACHE_ENV, DEFAULT_ROOT, LOCK_DIR, CacheError, ensure_cache
from productdoc_fences import Fence, Problem, read_fences

WRAPPER: Path = Path(__file__).resolve().parent / "productdoc.sh"
CHECK_SCRIPT: Path = Path(__file__).resolve().parent / "productdoc-previews" / "check.mjs"
NODE: str = "node"
NODE_MISSING: str = "node not found: install Node 22.12 or newer"
START_SECONDS: float = 60.0
CHROMIUM_MISSING: int = 2
PLAYWRIGHT: str = json.loads((LOCK_DIR / "package.json").read_text(encoding="utf-8"))["dependencies"]["playwright"]
DEPS_MESSAGE: str = f"Chromium does not open: run sudo npx playwright@{PLAYWRIGHT} install-deps chromium"
TAIL_LINES: int = 20
NO_RESULT: str = "the check gave no result for it"
READY_PATH: str = "/__diffmap/previews/previews.html"
TEXT_LIMIT: int = 200


class BrowserError(Exception):
    """The viewer of the document cannot be started."""


def running_viewer(doc: Path, listing: str) -> str | None:
    """The url of the running viewer that serves doc, or None when the listing names none."""
    target: str = str(doc.resolve())
    try:
        instances: list[dict[str, str]] = json.loads(listing)["instances"]
        found: list[str] = [item["url"] for item in instances if item["file"] == target]
    except (ValueError, KeyError, TypeError):
        return None
    return found[0] if found else None


def flow_positions(doc: Path) -> dict[str, tuple[str, int]]:
    """The page and line of the first body line of every flow state in the document."""
    positions: dict[str, tuple[str, int]] = {}
    for page in sorted(doc.glob("*.md")):
        for fence in read_fences(page.read_text(encoding="utf-8")):
            if fence.language == "flow":
                _add_positions(positions, page.name, fence)
    return positions


def _add_positions(positions: dict[str, tuple[str, int]], page: str, fence: Fence) -> None:
    """Records the position of each non-empty body line of one flow fence, keeping the first."""
    for index, line in enumerate(fence.body):
        if line.strip():
            positions.setdefault(_state(line), (page, fence.line + index + 1))


def _state(line: str) -> str:
    """The state name of a flow line: the text before its first colon, after its last `#`."""
    return line.split(":", 1)[0].strip().rsplit("#", 1)[-1]


def state_problems(output: str, positions: dict[str, tuple[str, int]]) -> list[Problem]:
    """The problems of the failed states and their findings, read from the checker's JSON lines."""
    problems: list[Problem] = []
    for report in _reports(output):
        state: str = report["state"]
        page, line = positions.get(state, ("README.md", 0))
        if not report["ok"]:
            problems.append(Problem(page, line, f'{state} did not reach its text in 15 s: "{report["text"][:TEXT_LIMIT]}"'))
        problems.extend(Problem(page, line, f"{state}: {item}") for item in report["problems"])
    return problems


def _reports(output: str) -> list[dict[str, Any]]:
    """The JSON objects among the lines of the checker's output; other lines are skipped."""
    reports: list[dict[str, Any]] = []
    for line in output.splitlines():
        try:
            value: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            reports.append(value)
    return reports


@contextmanager
def open_viewer(doc: Path, root: Path) -> Iterator[str]:
    """Yields the url of a viewer for doc, reusing a running one or starting and stopping its own."""
    listing: str = subprocess.run(
        [str(WRAPPER), "list", "--format", "json"], capture_output=True, encoding="utf-8", check=False
    ).stdout
    url: str | None = running_viewer(doc, listing)
    if url is not None:
        yield url
    else:
        with _served(doc, root) as started:
            yield started


@contextmanager
def _served(doc: Path, root: Path) -> Iterator[str]:
    """Starts a viewer for doc on a free port and yields its url until it is shut down."""
    port: int = _free_port()
    with tempfile.TemporaryFile() as output:
        process: subprocess.Popen[bytes] = subprocess.Popen(
            [str(WRAPPER), "serve", str(doc), "--root", str(root), "--port", str(port)],
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            url: str = _wait_for_viewer(process, port, output)
            try:
                yield url
            finally:
                _shutdown(port)
        finally:
            _stop(process)


def _free_port() -> int:
    """A port on 127.0.0.1 that nothing is listening on at the moment."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


def _wait_for_viewer(process: subprocess.Popen[bytes], port: int, output: IO[bytes]) -> str:
    """The url once the viewer answers; raises BrowserError with its last output when it exits or times out."""
    url: str = f"http://127.0.0.1:{port}/"
    deadline: float = time.monotonic() + START_SECONDS
    while process.poll() is None and time.monotonic() < deadline:
        if _answers(port):
            return url
        time.sleep(0.2)
    raise BrowserError("the viewer did not start:\n" + _tail(output))


def _answers(port: int) -> bool:
    """Tells whether the viewer on 127.0.0.1 at port serves its built previews page within a second."""
    try:
        return _request(port, "GET", READY_PATH) == HTTPStatus.OK
    except (OSError, http.client.HTTPException):
        return False


def _request(port: int, method: str, path: str) -> int:
    """Sends one request to 127.0.0.1 at port, reads its answer and returns its status."""
    connection: http.client.HTTPConnection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request(method, path)
        response: http.client.HTTPResponse = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


def _tail(output: IO[bytes]) -> str:
    """The last lines of what a process wrote to its temporary output file."""
    output.seek(0)
    lines: list[str] = output.read().decode("utf-8", errors="replace").splitlines()
    return "\n".join(lines[-TAIL_LINES:]).strip()


def _shutdown(port: int) -> None:
    """Asks the viewer on 127.0.0.1 at port to shut down, ignoring any failure."""
    with suppress(OSError, http.client.HTTPException):
        _request(port, "POST", "/__diffmap/shutdown")


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Terminates the process and waits for it, killing it when it does not exit in five seconds."""
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def browser_check(doc: Path, root: Path, states: list[str]) -> list[Problem]:
    """Runs every state of the document's flows in Chromium and returns the problems of the states that fail."""
    try:
        cache: Path = ensure_cache(LOCK_DIR, Path(os.environ.get(CACHE_ENV) or DEFAULT_ROOT))
        out: Path = doc / ".check"
        out.mkdir(exist_ok=True)
        with open_viewer(doc, root) as url:
            completed: subprocess.CompletedProcess[str] | None = _run_with_chromium(url, out, cache, states)
    except (CacheError, BrowserError) as error:
        return [Problem("README.md", 0, str(error))]
    if completed is None:
        return [Problem("README.md", 0, DEPS_MESSAGE)]
    positions: dict[str, tuple[str, int]] = flow_positions(doc)
    return state_problems(completed.stdout, positions) + _unreported(completed, states, positions)


def _run_with_chromium(url: str, out: Path, cache: Path, states: list[str]) -> subprocess.CompletedProcess[str] | None:
    """The check's result, after installing Chromium once when it is missing; None when it still does not open."""
    completed: subprocess.CompletedProcess[str] = _run_check(url, out, cache, states)
    if completed.returncode == CHROMIUM_MISSING:
        _install_chromium(cache)
        completed = _run_check(url, out, cache, states)
    return None if completed.returncode == CHROMIUM_MISSING else completed


def _unreported(
    completed: subprocess.CompletedProcess[str], states: list[str], positions: dict[str, tuple[str, int]]
) -> list[Problem]:
    """One problem per requested state that has no JSON line in the check's output, with the reason the check gave."""
    reported: set[Any] = {report.get("state") for report in _reports(completed.stdout)}
    reason: str = _failure_reason(completed)
    problems: list[Problem] = []
    for state in states:
        if state not in reported:
            page, line = positions.get(state, ("README.md", 0))
            problems.append(Problem(page, line, f"{state} did not run: {reason}"))
    return problems


def _failure_reason(completed: subprocess.CompletedProcess[str]) -> str:
    """The last non-empty stderr line when the check failed without any JSON line, else the no-result text."""
    if completed.returncode == 0 or _reports(completed.stdout):
        return NO_RESULT
    lines: list[str] = [line for line in completed.stderr.splitlines() if line.strip()]
    return lines[-1] if lines else NO_RESULT


def _run_check(url: str, out: Path, cache: Path, states: list[str]) -> subprocess.CompletedProcess[str]:
    """Runs check.mjs in Node against the viewer at url for the given states; a node that cannot start is a BrowserError."""
    env: dict[str, str] = {**os.environ, "PRODUCTDOC_CACHE": str(cache)}
    try:
        return subprocess.run(
            [NODE, str(CHECK_SCRIPT), url, str(out), *states],
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=env,
        )
    except OSError as error:
        raise BrowserError(NODE_MISSING) from error


def _install_chromium(cache: Path) -> None:
    """Installs the Chromium that Playwright in the cache needs; a node that cannot start is a BrowserError."""
    try:
        subprocess.run(
            [NODE, str(cache / "node_modules" / "playwright" / "cli.js"), "install", "chromium"],
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise BrowserError(NODE_MISSING) from error
