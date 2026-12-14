"""The Skill calls a session has made, read from its transcripts."""

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from skill_calls import invoked

from test_spoiler_hook import skill_call, transcript

JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(),
    lambda children: st.lists(children) | st.dictionaries(st.text(), children),
)
TEXT_LINES = st.text(alphabet=st.characters(exclude_characters="\r\n", exclude_categories=("Cs",)))
NOISE = st.lists(st.one_of(JSON_VALUES.map(json.dumps), TEXT_LINES))


def test_the_skills_of_both_transcripts_are_united(tmp_path: Path) -> None:
    main = transcript(tmp_path / "main.jsonl", [skill_call("harmless:bonsai")])
    agent = transcript(tmp_path / "agent.jsonl", [skill_call("harmless:leash")])
    payload = {"transcript_path": str(main), "agent_transcript_path": str(agent)}
    assert invoked(payload) == frozenset({"bonsai", "leash"})


@pytest.mark.parametrize("agent_id", ["a1b2", "agent-a1b2"], ids=["bare-id", "prefixed-id"])
def test_a_subagent_reads_its_own_transcript_beside_the_session(tmp_path: Path, agent_id: str) -> None:
    main = transcript(tmp_path / "session.jsonl", [skill_call("harmless:leash")])
    (tmp_path / "session" / "subagents").mkdir(parents=True)
    transcript(tmp_path / "session" / "subagents" / "agent-a1b2.jsonl", [skill_call("harmless:bonsai")])
    assert invoked({"transcript_path": str(main), "agent_id": agent_id}) == frozenset({"bonsai", "leash"})


def test_a_subagent_without_its_transcript_still_reads_the_session(tmp_path: Path) -> None:
    main = transcript(tmp_path / "session.jsonl", [skill_call("harmless:leash")])
    assert invoked({"transcript_path": str(main), "agent_id": "a1b2"}) == frozenset({"leash"})


@pytest.mark.parametrize("case", ["no-key", "missing-file", "folder"])
def test_no_readable_transcript_gives_none(tmp_path: Path, case: str) -> None:
    payloads: dict[str, dict[str, Any]] = {
        "no-key": {},
        "missing-file": {"transcript_path": str(tmp_path / "gone.jsonl")},
        "folder": {"transcript_path": str(tmp_path)},
    }
    assert invoked(payloads[case]) is None


@pytest.mark.parametrize("skill", [7, None, ["harmless:leash"]], ids=["number", "null", "list"])
def test_a_skill_input_that_is_not_text_names_nothing(tmp_path: Path, skill: object) -> None:
    block = {"type": "tool_use", "name": "Skill", "input": {"skill": skill}}
    path = transcript(tmp_path / "session.jsonl", [{"type": "assistant", "message": {"content": [block]}}])
    assert invoked({"transcript_path": str(path)}) == frozenset()


def typed(command: str) -> dict[str, Any]:
    """The transcript line Claude Code writes when the user types the slash command."""
    content = f"<command-message>{command}</command-message>\n<command-name>/{command}</command-name>"
    return {"type": "user", "message": {"role": "user", "content": content}}


def test_a_skill_the_user_typed_as_a_command_counts(tmp_path: Path) -> None:
    path = transcript(tmp_path / "session.jsonl", [typed("harmless:bonsai")])
    assert invoked({"transcript_path": str(path)}) == frozenset({"bonsai"})


QUOTED = "Explain what <command-name>/harmless:bonsai</command-name> does."


@pytest.mark.parametrize("content", [[{"type": "tool_result", "content": QUOTED}], QUOTED], ids=["tool-result", "prompt"])
def test_a_command_quoted_in_other_text_does_not_count(tmp_path: Path, content: object) -> None:
    path = transcript(tmp_path / "session.jsonl", [{"type": "user", "message": {"role": "user", "content": content}}])
    assert invoked({"transcript_path": str(path)}) == frozenset()


@settings(max_examples=100)
@given(NOISE)
def test_only_the_skill_call_among_any_noise_is_read(noise: list[str]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "session.jsonl"
        lines = [*noise, json.dumps(skill_call("harmless:spoiler"))]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        assert invoked({"transcript_path": str(path)}) == frozenset({"spoiler"})
