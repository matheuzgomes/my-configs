"""The harmless hooks answer a tool call the way rules/agents.md says, run the way Claude Code runs them."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

PLUGIN = Path(__file__).resolve().parent.parent
EXPLORE = ["python3", str(PLUGIN / "hooks" / "explore-model-effort.py")]
BUDGET = ["python3", str(PLUGIN / "hooks" / "subagent-context-budget.py")]
BUDGETS = {"SUBAGENT_CONTEXT_BUDGET": "250000", "SUBAGENT_CONTEXT_BUDGET_HAIKU": "95000"}
HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
AGENT = "agent-a1"
ALLOW = "allow"
DENY = "deny"


def decision(command: list[str], payload: dict) -> str:
    """The hook's permission decision for the payload: `allow` when it prints nothing."""
    done = subprocess.run(command, input=json.dumps(payload), capture_output=True, text=True, check=True, env=os.environ | BUDGETS)
    return json.loads(done.stdout)["hookSpecificOutput"].get("permissionDecision", ALLOW) if done.stdout else ALLOW


def note(payload: dict) -> str:
    """The context the budget hook adds to the tool call, or empty text when it adds none."""
    done = subprocess.run(BUDGET, input=json.dumps(payload), capture_output=True, text=True, check=True, env=os.environ | BUDGETS)
    return json.loads(done.stdout)["hookSpecificOutput"].get("additionalContext", "") if done.stdout else ""


def usage(model: str, tokens: int) -> dict:
    """An assistant transcript line whose prompt and reply add up to `tokens`."""
    counts = {"input_tokens": tokens - 30, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 10, "output_tokens": 10}
    return {"type": "assistant", "message": {"model": model, "usage": counts}}


def tool_result(characters: int) -> dict:
    """A user transcript line carrying one tool result of `characters` characters."""
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * characters}]}}


def transcript(path: Path, lines: list[dict]) -> Path:
    """Write the lines as a JSONL transcript at path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def call(path: Path, agent: str | None = AGENT, tool: str = "Read") -> dict:
    """A PreToolUse payload of a tool call, from the subagent `agent` or from the main chat when it is None."""
    payload: dict = {"tool_name": tool, "transcript_path": str(path)}
    if agent is not None:
        payload["agent_id"] = agent
    return payload


@pytest.mark.parametrize(
    ("tool_input", "expected"),
    [
        pytest.param({"subagent_type": "Explore", "model": "haiku", "effort": "low"}, ALLOW, id="haiku-low"),
        pytest.param({"subagent_type": "Explore", "model": "sonnet", "effort": "high"}, ALLOW, id="sonnet-high"),
        pytest.param({"subagent_type": "Explore", "effort": "low"}, DENY, id="no-model"),
        pytest.param({"subagent_type": "Explore", "model": "opus", "effort": "low"}, DENY, id="opus"),
        pytest.param({"subagent_type": "Explore", "model": "haiku"}, DENY, id="no-effort"),
        pytest.param({"subagent_type": "Explore", "model": "haiku", "effort": "max"}, DENY, id="effort-max"),
        pytest.param({"subagent_type": "general-purpose", "model": "opus"}, ALLOW, id="other-type"),
        pytest.param({}, ALLOW, id="no-type"),
    ],
)
def test_explore_needs_an_allowed_model_and_effort(tool_input: dict, expected: str) -> None:
    assert decision(EXPLORE, {"tool_input": tool_input}) == expected


def test_explore_refusal_names_the_values_it_was_called_with() -> None:
    done = subprocess.run(EXPLORE, input=json.dumps({"tool_input": {"subagent_type": "Explore", "model": "opus"}}), capture_output=True, text=True, check=True)
    reason: str = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason == (
        "Blocked: Explore called with model='opus', effort=None. Explore needs explicit model and effort "
        "(harmless plugin, rules/agents.md): haiku/low to locate, sonnet/medium to trace a flow or gather conventions, "
        "sonnet/high to audit a whole repository. Haiku or Sonnet only."
    )


@pytest.mark.parametrize(
    ("model", "tokens", "expected"),
    [
        pytest.param(HAIKU, 94_999, ALLOW, id="haiku-under"),
        pytest.param(HAIKU, 95_000, DENY, id="haiku-at"),
        pytest.param(SONNET, 249_999, ALLOW, id="sonnet-under"),
        pytest.param(SONNET, 250_000, DENY, id="sonnet-at"),
    ],
)
def test_a_subagent_is_denied_once_its_context_reaches_its_models_budget(tmp_path: Path, model: str, tokens: int, expected: str) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(model, tokens)])
    assert decision(BUDGET, call(path)) == expected


@pytest.mark.parametrize("agent", [AGENT, "a1"])
def test_the_subagent_transcript_is_found_beside_the_session_transcript(tmp_path: Path, agent: str) -> None:
    transcript(tmp_path / "session" / "subagents" / f"{AGENT}.jsonl", [usage(HAIKU, 96_000)])
    assert decision(BUDGET, call(tmp_path / "session.jsonl", agent)) == DENY


@pytest.mark.parametrize(
    ("agent", "tool"),
    [pytest.param(None, "Read", id="main-chat"), pytest.param(AGENT, "SubagentHandback", id="handback")],
)
def test_the_main_chat_and_the_handback_pass_over_any_budget(tmp_path: Path, agent: str | None, tool: str) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(SONNET, 900_000)])
    assert decision(BUDGET, call(path, agent, tool)) == ALLOW


@pytest.mark.parametrize(("characters", "expected"), [(19_996, ALLOW), (20_000, DENY)])
def test_tool_results_after_the_last_reply_count_four_characters_a_token(tmp_path: Path, characters: int, expected: str) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [tool_result(400_000), usage(HAIKU, 90_000), tool_result(characters)])
    assert decision(BUDGET, call(path)) == expected


def test_a_synthetic_reply_does_not_reset_the_context(tmp_path: Path) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(HAIKU, 96_000), usage("<synthetic>", 30)])
    assert decision(BUDGET, call(path)) == DENY


def test_a_null_usage_count_counts_as_zero(tmp_path: Path) -> None:
    line = usage(HAIKU, 96_000)
    line["message"]["usage"]["output_tokens"] = None
    path = transcript(tmp_path / f"{AGENT}.jsonl", [line])
    assert decision(BUDGET, call(path)) == DENY


def test_a_missing_subagent_transcript_passes(tmp_path: Path) -> None:
    assert decision(BUDGET, call(tmp_path / f"{AGENT}.jsonl")) == ALLOW


def test_a_line_still_being_written_is_skipped(tmp_path: Path) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(HAIKU, 96_000)])
    with path.open("a", encoding="utf-8") as sink:
        sink.write('{"type": "user", "message": {"content": [{"type": "tool_res')
    assert decision(BUDGET, call(path)) == DENY


@pytest.mark.parametrize(
    ("model", "tokens", "expected"),
    [
        pytest.param(
            HAIKU,
            76_000,
            "Context at 76000 of 95000 tokens. Finish the file you are on and hand back with SubagentHandback: "
            "what is done, what is left and which files you changed.",
            id="haiku-at-four-fifths",
        ),
        pytest.param(HAIKU, 75_999, "", id="haiku-under-four-fifths"),
        pytest.param(
            SONNET,
            200_000,
            "Context at 200000 of 250000 tokens. Finish the file you are on and hand back with SubagentHandback: "
            "what is done, what is left and which files you changed.",
            id="sonnet-at-four-fifths",
        ),
        pytest.param(SONNET, 199_999, "", id="sonnet-under-four-fifths"),
    ],
)
def test_a_subagent_past_four_fifths_of_its_budget_is_told_to_wrap_up(tmp_path: Path, model: str, tokens: int, expected: str) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(model, tokens)])
    assert note(call(path)) == expected


def test_a_wrap_up_note_still_allows_the_call(tmp_path: Path) -> None:
    path = transcript(tmp_path / f"{AGENT}.jsonl", [usage(HAIKU, 90_000)])
    assert decision(BUDGET, call(path)) == ALLOW


@settings(max_examples=100, deadline=None)
@given(text=st.text(), names_an_agent=st.booleans())
def test_any_payload_text_passes_without_output(text: str, *, names_an_agent: bool) -> None:
    payload = ('{"agent_id": ' + text) if names_an_agent else text
    done = subprocess.run(BUDGET, input=payload, capture_output=True, text=True, check=False, env=os.environ | BUDGETS)
    assert (done.returncode, done.stdout) == (0, "")
