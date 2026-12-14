import json
from pathlib import Path

import pytest

from test_hooks import COMMENTED, edit, stop
from tests.support import hook

pytestmark = pytest.mark.usefixtures("analyzer_memo")

DENIAL = "Context budget reached (96000 of 95000 tokens). Call no tool except SubagentHandback."


def agent_transcript(tmp_path: Path, result: str, *, error: bool = True) -> Path:
    path = tmp_path / "agent-a1.jsonl"
    lines = [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Edit", "input": {}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": error, "content": result}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "handing back"}]}},
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def subagent_stop(transcript: Path) -> dict | None:
    payload = {"session_id": "s1", "agent_id": "a1", "transcript_path": "", "agent_transcript_path": str(transcript), "last_assistant_message": ""}
    return hook("stop", payload)


@pytest.mark.parametrize(
    ("result", "error", "expected"),
    [
        pytest.param(DENIAL, True, None, id="a_subagent_past_its_budget_stops_without_a_block"),
        pytest.param("File written.", False, "block", id="a_subagent_within_its_budget_is_blocked"),
        pytest.param("    18\t" + DENIAL, False, "block", id="a_read_that_shows_the_denial_text_is_still_blocked"),
        pytest.param("grep: " + DENIAL, True, "block", id="an_error_that_quotes_the_denial_is_still_blocked"),
    ],
)
def test_the_subagent_stop_blocks_only_within_the_budget(repository: Path, tmp_path: Path, result: str, *, error: bool, expected: str | None):
    edit(repository / "src" / "m.py", None, COMMENTED, agent="a1")
    assert (subagent_stop(agent_transcript(tmp_path, result, error=error)) or {}).get("decision") == expected


def test_the_main_stop_still_owes_what_a_subagent_left_past_its_budget(repository: Path, tmp_path: Path):
    edit(repository / "src" / "m.py", None, COMMENTED, agent="a1")
    subagent_stop(agent_transcript(tmp_path, DENIAL))
    assert stop()["decision"] == "block"
