"""The names of the skills a session has invoked, by the Skill tool or as a slash command the user typed, read from its transcripts."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

TRANSCRIPT_KEYS = ("agent_transcript_path", "transcript_path")
TYPED_COMMAND = re.compile(r"<command-name>/(?:harmless:)?([^<\s]+)</command-name>")


def invoked(payload: dict[str, Any]) -> frozenset[str] | None:
    transcripts: list[list[str] | None] = [read_lines(payload.get(key)) for key in TRANSCRIPT_KEYS]
    transcripts.append(read_lines(subagent_transcript(payload)))
    readable: list[list[str]] = [lines for lines in transcripts if lines is not None]
    if not readable:
        return None
    return frozenset(name for lines in readable for name in skill_names(lines))


def subagent_transcript(payload: dict[str, Any]) -> str | None:
    """The transcript of the subagent that made the call, beside the session's: a subagent's tool calls carry its agent_id and the session's transcript_path only."""
    agent_id: object = payload.get("agent_id")
    session: object = payload.get("transcript_path")
    if not isinstance(agent_id, str) or not agent_id or not isinstance(session, str) or not session:
        return None
    return str(Path(session).with_suffix("") / "subagents" / f"agent-{agent_id.removeprefix('agent-')}.jsonl")


def read_lines(raw: object) -> list[str] | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return Path(raw).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None


def skill_names(lines: list[str]) -> Iterator[str]:
    for line in lines:
        entry: Any = parse(line)
        yield from typed_commands(entry)
        for block in assistant_blocks(entry):
            name: str | None = skill_name(block)
            if name is not None:
                yield name


def parse(line: str) -> Any:
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def typed_commands(entry: Any) -> list[str]:
    if not isinstance(entry, dict) or entry.get("type") != "user":
        return []
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return TYPED_COMMAND.findall(content) if isinstance(content, str) and content.startswith("<command-") else []


def assistant_blocks(entry: Any) -> list[Any]:
    if not isinstance(entry, dict) or entry.get("type") != "assistant":
        return []
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, list) else []


def skill_name(block: Any) -> str | None:
    if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("name") != "Skill":
        return None
    tool_input = block.get("input")
    skill: object = tool_input.get("skill") if isinstance(tool_input, dict) else None
    return skill.removeprefix("harmless:") if isinstance(skill, str) else None
