#!/usr/bin/env python3
"""PreToolUse hook on a subagent: denies its tool calls once its context reaches the budget, and notes the wrap-up at four fifths of it."""

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

GENERAL_BUDGET: int = int(os.environ.get("SUBAGENT_CONTEXT_BUDGET", "250000"))
HAIKU_BUDGET: int = int(os.environ.get("SUBAGENT_CONTEXT_BUDGET_HAIKU", "95000"))
BLOCK_SIZE = 64 * 1024
USAGE_MARKER = b'"cache_read_input_tokens"'
SYNTHETIC_MARKER = b"<synthetic>"
TOKEN_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
CHARACTERS_PER_TOKEN = 4
DENY_REASON = (
    "Context budget reached ({context} of {budget} tokens). Call no tool except SubagentHandback. "
    "Hand back now: what is done, what is left, which files you changed and whether the gates pass. "
    "If a stop hook then blocks, end your reply with one line per violation it names, "
    "`path: rule: context budget reached`. The orchestrator dispatches a fresh subagent for the rest."
)
NOTE = (
    "Context at {context} of {budget} tokens. Finish the file you are on and hand back with SubagentHandback: "
    "what is done, what is left and which files you changed."
)


def parse(line: str | bytes) -> dict[str, Any] | None:
    """The line as a JSON object, or None when it is not one."""
    try:
        value: object = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def agent_transcript(transcript: str, agent_id: str) -> Path:
    """The subagent's transcript: the path itself when it is one, else the file beside the session transcript."""
    if Path(transcript).name.startswith("agent-"):
        return Path(transcript)
    session = transcript.removesuffix(".jsonl")
    return Path(session) / "subagents" / f"agent-{agent_id.removeprefix('agent-')}.jsonl"


def subagent_transcript(text: str) -> Path | None:
    """The transcript of the subagent that makes the tool call, or None when the hook lets the call pass."""
    if '"agent_id"' not in text:
        return None
    payload = parse(text)
    if payload is None:
        return None
    agent_id = payload.get("agent_id")
    transcript = payload.get("transcript_path")
    if not isinstance(agent_id, str) or not agent_id:
        return None
    if not isinstance(transcript, str) or not transcript:
        return None
    if payload.get("tool_name") == "SubagentHandback":
        return None
    return agent_transcript(transcript, agent_id)


def reversed_lines(handle: BinaryIO) -> Iterator[bytes]:
    """The lines of the file from its last one to its first, read in blocks from the end."""
    position = handle.seek(0, os.SEEK_END)
    carry = b""
    while position > 0:
        step = min(BLOCK_SIZE, position)
        position -= step
        handle.seek(position)
        parts: list[bytes] = (handle.read(step) + carry).split(b"\n")
        carry = parts[0]
        yield from reversed(parts[1:])
    yield carry


def reply_of(line: bytes) -> tuple[str, int] | None:
    """The model and the prompt-plus-reply tokens of an assistant line, or None when the line carries no usage."""
    record = parse(line)
    if record is None:
        return None
    message = record.get("message")
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return None
    counts: list[object] = [usage.get(key) for key in TOKEN_KEYS]
    return str(message.get("model", "")), sum(count for count in counts if isinstance(count, int))


def find_reply(handle: BinaryIO) -> tuple[str, int, list[bytes]] | None:
    """The model and tokens of the last reply, with the lines written after it, or None when there is no reply."""
    after: list[bytes] = []
    for line in reversed_lines(handle):
        if USAGE_MARKER in line and SYNTHETIC_MARKER not in line:
            reply = reply_of(line)
            if reply is not None:
                model, tokens = reply
                return model, tokens, after
        after.append(line)
    return None


def result_length(result: dict[str, Any]) -> int:
    """The length of a tool result's content: its characters when it is text, else its JSON text."""
    content = result.get("content")
    return len(content) if isinstance(content, str) else len(json.dumps(content))


def tool_result_characters(line: bytes) -> int:
    """The characters of the tool results a user line carries, or 0 for any other line."""
    record = parse(line)
    if record is None or record.get("type") != "user":
        return 0
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return 0
    return sum(result_length(item) for item in content if isinstance(item, dict) and item.get("type") == "tool_result")


def respond(context: int, budget: int) -> None:
    """Prints the deny at or past the budget, the wrap-up note from four fifths of it, and nothing before that."""
    if context >= budget:
        reason = DENY_REASON.format(context=context, budget=budget)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    elif context * 5 >= budget * 4:
        note = NOTE.format(context=context, budget=budget)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))


def main() -> None:
    """Reads the PreToolUse payload from stdin and prints the budget decision for its subagent, if it has one."""
    path = subagent_transcript(sys.stdin.read())
    if path is None:
        return
    try:
        with path.open("rb") as handle:
            found = find_reply(handle)
    except OSError:
        return
    if found is None:
        return
    model, tokens, after = found
    context = tokens + sum(tool_result_characters(line) for line in after) // CHARACTERS_PER_TOKEN
    budget = HAIKU_BUDGET if "haiku" in model else GENERAL_BUDGET
    respond(context, budget)


if __name__ == "__main__":
    main()
