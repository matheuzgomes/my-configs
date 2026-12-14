"""Decide whether a Claude Code file tool may read or write a path, grep or glob a secret, or put a secret into a file."""

import re
from collections.abc import Callable

from guardlib.rules import Answer
from guardlib.secrets import is_secret_path, mentions_secret_path, scan

SETTINGS: re.Pattern[str] = re.compile(r"(^|/)\.claude/settings(\.local)?\.json$")
READ_REASON: str = "{path} is a secret file. Read .env.example for the variable names, or ask the user for the value."
WRITE_REASON: str = "{path} is a secret file. The user creates and edits it: tell them which variable to add."
PUT_REASON: str ="The {tool} would put a secret ({rules}) into {path}. Read the value from an environment variable instead."
GUARD_REASON: str = "This changes HARMLESS_GUARDS, which turns the guards off. Needs the user's approval."
WRITE_PATH_KEY: dict[str, str] = {
    "Write": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "NotebookEdit": "notebook_path",
}
WRITE_TEXTS: dict[str, Callable[[dict[str, object]], list[str]]] = {
    "Write": lambda data: [_text(data, "content")],
    "Edit": lambda data: [_text(data, "new_string")],
    "MultiEdit": lambda data: _multi_edit_texts(data),
    "NotebookEdit": lambda data: [_text(data, "new_source")],
}


def _text(data: dict[str, object], key: str) -> str:
    """The string under the key, or an empty string when the key is missing or not text."""
    value: object = data.get(key)
    return value if isinstance(value, str) else ""


def _multi_edit_texts(data: dict[str, object]) -> list[str]:
    """The new_string of every edit in a MultiEdit payload."""
    edits: object = data.get("edits")
    if not isinstance(edits, list):
        return []
    return [_text(edit, "new_string") for edit in edits if isinstance(edit, dict)]


def _read(_tool: str, data: dict[str, object]) -> Answer | None:
    """Deny a Read of a secret file."""
    path: str = _text(data, "file_path")
    if path and is_secret_path(path):
        return Answer("deny", READ_REASON.format(path=path))
    return None


def _grep(_tool: str, data: dict[str, object]) -> Answer | None:
    """Deny a Grep that searches a secret file, matches a secret glob or asks for env files."""
    path: str = _text(data, "path")
    glob: str = _text(data, "glob")
    secret_path: bool = bool(path) and is_secret_path(path)
    secret_glob: bool = bool(glob) and mentions_secret_path(glob)
    if secret_path or secret_glob or data.get("type") == "env":
        return Answer("deny", READ_REASON.format(path=path or glob or "env"))
    return None


def _rule_ids(texts: list[str]) -> list[str]:
    """The unique rule ids that match any of the texts, in first-seen order."""
    return list(dict.fromkeys(rule for text in texts for rule in scan(text)))


def _write(tool: str, data: dict[str, object]) -> Answer | None:
    """Deny a write of a secret file or of a secret value, and ask before a guard switch is written."""
    path: str = _text(data, WRITE_PATH_KEY[tool])
    if path and is_secret_path(path):
        return Answer("deny", WRITE_REASON.format(path=path))
    texts: list[str] = WRITE_TEXTS[tool](data)
    rules: list[str] = _rule_ids(texts)
    if rules:
        return Answer("deny", PUT_REASON.format(tool=tool, rules=", ".join(rules), path=path))
    if SETTINGS.search(path) and any("HARMLESS_GUARDS" in text for text in texts):
        return Answer("ask", GUARD_REASON)
    return None


HANDLERS: dict[str, Callable[[str, dict[str, object]], Answer | None]] = {
    "Read": _read,
    "Grep": _grep,
    "Write": _write,
    "Edit": _write,
    "MultiEdit": _write,
    "NotebookEdit": _write,
}


def decide_files(payload: dict[str, object]) -> Answer | None:
    """The guard decision for one file tool call, or None when the call may proceed."""
    tool: object = payload.get("tool_name")
    data: object = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(data, dict):
        return None
    handler = HANDLERS.get(tool)
    if handler is None:
        return None
    return handler(tool, data)
