"""Claude never loosens gate config: deny an edit that loosens, ask about one the guard cannot judge."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from quality_gates import config_files
from quality_gates.config_files import Kind
from quality_gates.config_rules import Change, compare

WHOLE_FILE_KINDS = frozenset({Kind.CI, Kind.PLUGIN})
LISTED_KEYS = 8
WHOLE_FILE_REASONS = {
    Kind.CI: "a CI workflow can stop a gate from running, and the guard cannot read workflows",
    Kind.PLUGIN: "this file is part of the quality-gates plugin itself",
}


class Permission(StrEnum):
    """The PreToolUse permission decision."""

    DENY = "deny"
    ASK = "ask"


@dataclass(frozen=True, slots=True)
class Ruling:
    """What the guard answers and why."""

    permission: Permission
    reason: str


def proposed_text(tool_input: dict, current: str) -> str | None:
    """The file as the edit would leave it, or None when the edit would not apply."""
    if "content" in tool_input:
        return str(tool_input["content"])
    edits = tool_input.get("edits") or [tool_input]
    text = current
    for edit in edits:
        old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
        if old not in text:
            return None
        text = text.replace(old, new) if edit.get("replace_all") else text.replace(old, new, 1)
    return text


def review(path: Path, current: str | None, proposed: str) -> Ruling | None:
    """The guard's ruling on the edit, or None when the edit only tightens or does not touch a gate."""
    watched = config_files.kind(path)
    if watched is None or proposed == (current or ""):
        return None
    if watched in WHOLE_FILE_KINDS:
        return Ruling(Permission.ASK, f"quality-gates: {WHOLE_FILE_REASONS[watched]}. The user approves it only if the edit weakens no check.")
    old = config_files.settings(watched, path, current or "")
    new = config_files.settings(watched, path, proposed)
    if old is None or new is None:
        return Ruling(Permission.ASK, f"quality-gates: cannot parse {path.name} before or after the edit, so it cannot tell whether a gate loosens.")
    return _ruling(compare(old, new), created=current is None)


def _ruling(changes: dict[Change, list[str]], *, created: bool) -> Ruling | None:
    if changes[Change.LOOSEN] and not created:
        keys = _listing(changes[Change.LOOSEN])
        return Ruling(
            Permission.DENY,
            f"quality-gates: this edit loosens a gate ({keys}). Claude never loosens gate config: "
            "fix the code the gate flags, or tell the developer why the config should change.",
        )
    doubtful = changes[Change.UNKNOWN] + changes[Change.LOOSEN]
    if doubtful:
        return Ruling(
            Permission.ASK,
            f"quality-gates: cannot tell whether this edit weakens a gate ({_listing(doubtful)}). The user approves it only if it does not.",
        )
    return None


def _listing(keys: list[str]) -> str:
    shown = ", ".join(keys[:LISTED_KEYS])
    return shown if len(keys) <= LISTED_KEYS else f"{shown} and {len(keys) - LISTED_KEYS} more"
