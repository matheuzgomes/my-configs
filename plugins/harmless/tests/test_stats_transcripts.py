"""Tests for the usage read from Claude Code transcripts."""

import json
import tempfile
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from stats_transcripts import Agents, hook_name, read_usage, request_cost

SINCE: date = date(2026, 12, 1)
OPUS: str = "claude-opus-5-5"
HAIKU: str = "claude-haiku-5-5"


def _write(path: Path, records: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path


def _assistant(message_id: str, usage: dict[str, object], *, stamp: str = "2026-12-02T10:00:00Z", text: str = "") -> dict[str, object]:
    content: list[dict[str, str]] = [{"type": "text", "text": text}] if text else []
    return {"type": "assistant", "timestamp": stamp, "message": {"id": message_id, "model": OPUS, "usage": usage, "content": content}}


def _cost_state(total: float, by_model: dict[str, float]) -> dict[str, object]:
    return {"type": "cost-state", "totalCostUSD": total, "modelUsage": {model: {"costUSD": cost} for model, cost in by_model.items()}}


@pytest.mark.parametrize(
    ("model", "usage", "expected"),
    [
        pytest.param(OPUS, {"cache_read_input_tokens": 1_000_000}, 0.2, id="opus-cache-read"),
        pytest.param(OPUS, {"output_tokens": 1_000_000}, 20.0, id="opus-output"),
        pytest.param(OPUS, {"cache_creation": {"ephemeral_1h_input_tokens": 1_000_000}}, 8.0, id="opus-1h-write"),
        pytest.param(OPUS, {"cache_creation_input_tokens": 1_000_000}, 5.0, id="opus-write-without-split"),
        pytest.param(HAIKU, {"input_tokens": 50_000}, 0.005, id="haiku-short-prompt"),
        pytest.param(HAIKU, {"input_tokens": 200_000}, 0.1, id="haiku-long-prompt"),
        pytest.param("claude-unknown", {"input_tokens": 10}, 0.0, id="unknown-model"),
    ],
)
def test_request_cost_follows_the_price_list(model: str, usage: dict[str, object], expected: float) -> None:
    assert request_cost(model, usage) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        pytest.param('sh "${CLAUDE_PLUGIN_ROOT}/bin/hook" stop', "quality-gates stop", id="quality-gates"),
        pytest.param('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard-bash.py"', "guard-bash.py", id="python-hook"),
        pytest.param("$HOME/.local/lib/ai-memory/ai-memory hook --event stop", "ai-memory", id="ai-memory"),
        pytest.param('cat "${CLAUDE_PLUGIN_ROOT}"/rules/*.md', "cat", id="other"),
    ],
)
def test_hook_name_names_the_hook_behind_a_command(command: str, expected: str) -> None:
    assert hook_name(command) == expected


def test_a_session_takes_its_cost_from_the_last_cost_state(tmp_path: Path) -> None:
    _write(
        tmp_path / "-home-me-app" / "s1.jsonl",
        [
            {"type": "user", "timestamp": "2026-12-02T09:00:00Z"},
            _cost_state(1.0, {OPUS: 1.0}),
            _cost_state(12.5, {OPUS: 10.0, HAIKU: 2.5}),
        ],
    )
    (session,) = read_usage(tmp_path, SINCE).sessions
    assert (session.day, session.project, session.is_eval, session.cost_usd) == ("2026-12-02", "-home-me-app", False, 12.5)
    assert session.cost_by_model == {OPUS: 10.0, HAIKU: 2.5}


def test_the_day_comes_from_the_first_record_that_has_a_timestamp(tmp_path: Path) -> None:
    _write(
        tmp_path / "-home-me-app" / "s1.jsonl",
        [{"type": "mode", "mode": "normal"}, {"type": "user", "timestamp": "2026-12-03T09:00:00Z"}, _cost_state(1.0, {OPUS: 1.0})],
    )
    assert [session.day for session in read_usage(tmp_path, SINCE).sessions] == ["2026-12-03"]


def test_a_transcript_without_cost_state_gives_no_session(tmp_path: Path) -> None:
    _write(tmp_path / "-home-me-app" / "s1.jsonl", [{"type": "user", "timestamp": "2026-12-02T09:00:00Z"}])
    assert read_usage(tmp_path, SINCE).sessions == ()


def test_a_transcript_that_starts_before_the_window_is_left_out(tmp_path: Path) -> None:
    _write(tmp_path / "-home-me-app" / "s1.jsonl", [{"type": "user", "timestamp": "2026-11-30T23:00:00Z"}, _cost_state(3.0, {OPUS: 3.0})])
    assert read_usage(tmp_path, SINCE).sessions == ()


def test_an_eval_folder_counts_its_session_but_not_its_requests(tmp_path: Path) -> None:
    _write(
        tmp_path / "-tmp-harness-run" / "s1.jsonl",
        [_assistant("m1", {"cache_read_input_tokens": 150_000}), _cost_state(0.5, {OPUS: 0.5})],
    )
    usage = read_usage(tmp_path, SINCE)
    assert [session.is_eval for session in usage.sessions] == [True]
    assert usage.context_cost == {}


def test_main_requests_are_priced_once_in_their_context_bucket(tmp_path: Path) -> None:
    request: dict[str, object] = {"cache_read_input_tokens": 150_000, "output_tokens": 1_000}
    sidechain: dict[str, object] = {**_assistant("m2", {"cache_read_input_tokens": 50_000}), "isSidechain": True}
    _write(tmp_path / "-home-me-app" / "s1.jsonl", [_assistant("m1", request), _assistant("m1", request), sidechain])
    assert read_usage(tmp_path, SINCE).context_cost == {"100-200k": (1, pytest.approx(0.05))}


def test_subagents_are_summed_by_type(tmp_path: Path) -> None:
    session: Path = _write(tmp_path / "-home-me-app" / "s1.jsonl", [{"type": "user", "timestamp": "2026-12-02T09:00:00Z"}])
    folder: Path = session.with_suffix("") / "subagents"
    _write(
        folder / "agent-a1.jsonl",
        [
            {**_assistant("x1", {"output_tokens": 1_000_000}, stamp="2026-12-02T10:00:00Z"), "isSidechain": True},
            {"type": "user", "timestamp": "2026-12-02T10:01:30Z"},
        ],
    )
    (folder / "agent-a1.meta.json").write_text(json.dumps({"agentType": "Explore"}), encoding="utf-8")
    assert read_usage(tmp_path, SINCE).agents == {"Explore": Agents(runs=1, cost_usd=pytest.approx(20.0), seconds=90.0)}


def test_hook_durations_are_grouped_by_hook(tmp_path: Path) -> None:
    _write(
        tmp_path / "-home-me-app" / "s1.jsonl",
        [
            {"type": "user", "timestamp": "2026-12-02T09:00:00Z"},
            {"type": "attachment", "attachment": {"type": "hook_success", "command": "python3 hooks/guard-bash.py", "durationMs": 40}},
            {"type": "attachment", "attachment": {"type": "hook_blocking_error", "command": "python3 hooks/guard-bash.py", "durationMs": 60}},
            {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": 'sh "${CLAUDE_PLUGIN_ROOT}/bin/hook" stop', "durationMs": 12}]},
        ],
    )
    assert read_usage(tmp_path, SINCE).hook_ms == {"guard-bash.py": [40, 60], "quality-gates stop": [12]}


def test_triage_lines_are_counted_by_verdict(tmp_path: Path) -> None:
    text: str = "Triage:\na.py:3: accepted: a real bug\n- `src/b.py:4-6`: rejected: outside the change\nThe accepted ones are fixed."
    _write(tmp_path / "-home-me-app" / "s1.jsonl", [_assistant("m1", {}, text=text)])
    assert read_usage(tmp_path, SINCE).triage == {"accepted": 1, "rejected": 1}


@settings(max_examples=100, deadline=None)
@given(st.lists(st.text(alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\n\r"))))
def test_any_text_in_a_transcript_reads_as_no_session_and_raises_nothing(lines: list[str]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path: Path = Path(folder) / "-home-me-app" / "s1.jsonl"
        path.parent.mkdir()
        path.write_text("\n".join(lines), encoding="utf-8")
        assert read_usage(Path(folder), SINCE).sessions == ()
