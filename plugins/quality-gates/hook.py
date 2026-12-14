"""Entry point of the quality-gates hooks: reads the event from stdin and prints the hook's answer.

The gates parse the repository's code with this interpreter's `ast`, so a Python older than the
repository's would call new syntax broken. A hook that starts on Python older than 3.14 hands the
event to a 3.14 that uv already has, and stays on the current one when there is none. A crash or a
failed handover never passes silently: the hook logs the traceback and answers with a systemMessage.
After answering, the hook starts the resident server that serves the next events without this start-up,
unless QUALITY_GATES_SERVER is "off".
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

LOGGER = logging.getLogger("quality-gates")
MINIMUM = (3, 14)
REQUEST = ">=3.14"
HANDED_OVER = "QUALITY_GATES_HANDED_OVER"
SERVER_SWITCH = "QUALITY_GATES_SERVER"
FIND_TIMEOUT = 10
MESSAGE_LIMIT = 300
ASKS_ON_CRASH = frozenset({"pre-edit", "pre-bash", "pre-agent"})
CRASH_LOCK: threading.Lock = threading.Lock()


def newer_python() -> str | None:
    """A Python of at least 3.14 that uv already has, when this one is older and has not handed over yet."""
    uv = shutil.which("uv")
    if sys.version_info >= MINIMUM or os.environ.get(HANDED_OVER) or uv is None:
        return None
    try:
        done = subprocess.run(
            [uv, "python", "find", "--system", REQUEST],
            capture_output=True,
            text=True,
            timeout=FIND_TIMEOUT,
            env=os.environ | {"UV_PYTHON_DOWNLOADS": "never"},
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = done.stdout.strip()
    return found if done.returncode == 0 and found else None


def data_folder() -> Path:
    """The plugin's persistent data folder, found without importing quality_gates."""
    configured = os.environ.get("CLAUDE_PLUGIN_DATA")
    return Path(configured) if configured else Path.home() / ".claude" / "plugins" / "data" / "quality-gates"


def system_message(text: str) -> str:
    """The answer Claude Code reads as a system message that says `text`."""
    return json.dumps({"systemMessage": text})


def report(text: str) -> None:
    """Print the system message that says `text`."""
    sys.stdout.write(system_message(text))


def hand_over(found: str, event: str) -> None:
    """Run the event on the newer interpreter, and report it when that run cannot start or exits non-zero."""
    try:
        handed: subprocess.CompletedProcess[bytes] = subprocess.run(
            [found, __file__, *sys.argv[1:]], env=os.environ | {HANDED_OVER: "1"}, check=False
        )
    except OSError:
        report(f"quality-gates could not start {found} on {event}, so this event passed without checking")
        return
    if handed.returncode:
        report(f"quality-gates exited with code {handed.returncode} on {event}, so this event passed without checking")


def crash_handler(log: Path) -> logging.Handler:
    """A handler that overwrites log with the last record, or discards records when log cannot be opened."""
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        return logging.FileHandler(log, mode="w", encoding="utf-8")
    except OSError:
        return logging.NullHandler()


@contextmanager
def crash_logger(log: Path) -> Iterator[logging.Logger]:
    """Send the quality-gates logger's records to log for the block, and leave no handler behind."""
    handler = crash_handler(log)
    propagate = LOGGER.propagate
    LOGGER.propagate = False
    LOGGER.addHandler(handler)
    try:
        yield LOGGER
    finally:
        LOGGER.removeHandler(handler)
        LOGGER.propagate = propagate
        handler.close()


def crash_note(event: str, error: Exception) -> str:
    """The line that names the crashed event and its error, as the trace lists it."""
    return f"quality-gates crashed on {event} ({type(error).__name__})"


def crash_message(event: str, error: Exception, log: Path) -> str:
    """The text that names the error, what became of the event, and the log holding its traceback."""
    detail = str(error)[:MESSAGE_LIMIT]
    named = f"{crash_note(event, error).removesuffix(')')}: {detail})"
    outcome = "the action needs the user's approval" if event in ASKS_ON_CRASH else "this event passed without checking"
    return f"{named}, so {outcome}; last traceback in {log}"


def crash_answer(event: str, text: str) -> str:
    """A crash before a tool call asks the user to approve it; on any other event the crash passes as a system message."""
    if event not in ASKS_ON_CRASH:
        return system_message(text)
    decision = {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": text}
    return json.dumps({"systemMessage": text, "hookSpecificOutput": decision})


def _remember_crash(event: str, stdin_text: str, note: str) -> None:
    """Keep what the crashed event left unchecked; a failure while recording is logged, never raised."""
    try:
        from quality_gates import hooks

        hooks.after_crash(event, json.loads(stdin_text), note)
    except Exception:
        LOGGER.exception("quality-gates could not record the crash of %s", event)


def guarded(event: str, stdin_text: str, action: Callable[[], str]) -> str:
    """The answer of action, or the crash system message after logging the traceback to errors.log and remembering the crash."""
    try:
        return action()
    except Exception as error:
        log: Path = data_folder() / "errors.log"
        with CRASH_LOCK, crash_logger(log):
            LOGGER.exception("quality-gates crashed on %s", event)
            _remember_crash(event, stdin_text, crash_note(event, error))
        text = crash_message(event, error, log)
        return crash_answer(event, text)


def _answer(event: str, stdin_text: str) -> str:
    """The hook's answer to the event as JSON text, or "" when the hook has none."""
    from quality_gates import hooks

    answer: dict[str, object] | None = hooks.run(event, json.loads(stdin_text))
    return json.dumps(answer) if answer else ""


def respond(event: str, stdin_text: str) -> str:
    """The hook's answer to the event as JSON text, or the crash system message when it fails."""
    return guarded(event, stdin_text, lambda: _answer(event, stdin_text))


def main() -> None:
    """Answer the event the first argument names, on Python 3.14 when uv has it, then start the resident server."""
    event: str = sys.argv[1] if len(sys.argv) > 1 else ""
    found: str | None = newer_python()
    if found:
        hand_over(found, event)
        return
    stdin_text: str = sys.stdin.read()
    sys.stdout.write(guarded(event, stdin_text, lambda: _answer(event, stdin_text)))
    if os.environ.get(SERVER_SWITCH) != "off":
        from quality_gates import server

        server.ensure_running(data_folder(), Path(__file__).resolve().parent)


if __name__ == "__main__":
    main()
