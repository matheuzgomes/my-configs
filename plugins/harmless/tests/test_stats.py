"""Tests for the weekly harness report."""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from stats import main, render
from stats_gates import Gates
from stats_transcripts import Agents, Session, Usage

OPUS: str = "claude-opus-5-5"
HAIKU: str = "claude-haiku-5-5"


def _session(day: str, cost: float, by_model: dict[str, float], *, is_eval: bool = False) -> Session:
    return Session(day=day, project="-home-me-app", is_eval=is_eval, cost_usd=cost, cost_by_model=by_model)


def _usage(**fields: object) -> Usage:
    empty: dict[str, object] = {"sessions": (), "context_cost": {}, "agents": {}, "hook_ms": {}, "triage": {}}
    return Usage(**{**empty, **fields})


NO_GATES: Gates = Gates(blocks={}, longest_loop={}, released={})


def test_cost_per_day_lists_real_sessions_with_models_by_cost_and_sums_evals() -> None:
    sessions = (
        _session("2026-12-02", 10.0, {OPUS: 10.0}),
        _session("2026-12-02", 2.5, {HAIKU: 0.5, OPUS: 2.0}),
        _session("2026-12-03", 4.0, {HAIKU: 4.0}, is_eval=True),
    )
    lines: list[str] = render(_usage(sessions=sessions), NO_GATES, 7).splitlines()
    assert lines[0] == "# Harness stats, last 7 days"
    assert "| 2026-12-02 | 2 | 12.50 | opus-5-5 12.00, haiku-5-5 0.50 |" in lines
    assert "Evals: 1 sessions, 4.00 USD" in lines


def test_context_table_gives_each_bucket_its_share_in_size_order() -> None:
    usage = _usage(context_cost={"200-300k": (1, 1.0), "0-100k": (3, 3.0)})
    lines: list[str] = render(usage, NO_GATES, 7).splitlines()
    assert lines.index("| 0-100k | 3 | 3.00 | 75% |") < lines.index("| 200-300k | 1 | 1.00 | 25% |")


def test_subagents_are_listed_by_cost() -> None:
    usage = _usage(agents={"Explore": Agents(runs=2, cost_usd=0.64, seconds=180.0), "general-purpose": Agents(runs=9, cost_usd=1.5, seconds=7200.0)})
    lines: list[str] = render(usage, NO_GATES, 7).splitlines()
    assert lines.index("| general-purpose | 9 | 1.50 | 2.00 |") < lines.index("| Explore | 2 | 0.64 | 0.05 |")


def test_stop_gate_rows_show_main_and_subagent_stops_and_the_longest_loop() -> None:
    gates = Gates(blocks={("tests-green", "main"): 3, ("tests-green", "subagent"): 5, ("duplicate", "main"): 1}, longest_loop={"tests-green": 4, "duplicate": 1}, released={})
    lines: list[str] = render(_usage(), gates, 7).splitlines()
    assert lines.index("| tests-green | 3 | 5 | 4 |") < lines.index("| duplicate | 1 | 0 | 1 |")


def test_released_rows_name_the_most_released_file() -> None:
    gates = Gates(blocks={}, longest_loop={}, released={"duplicate": Counter({"target/a.py": 50, "src/b.py": 3})})
    assert "| duplicate | 53 | target/a.py (50) |" in render(_usage(), gates, 7).splitlines()


@pytest.mark.parametrize(
    ("triage", "expected"),
    [
        pytest.param({"accepted": 3, "rejected": 1}, "Accepted 3 of 4 findings (75%).", id="some"),
        pytest.param({}, "No triage lines.", id="none"),
    ],
)
def test_triage_line_gives_the_acceptance_rate(triage: dict[str, int], expected: str) -> None:
    assert expected in render(_usage(triage=triage), NO_GATES, 7).splitlines()


def test_hooks_are_listed_by_total_time_with_percentiles() -> None:
    usage = _usage(hook_ms={"guard-bash.py": [10, 20, 30, 40], "quality-gates stop": [2000]})
    lines: list[str] = render(usage, NO_GATES, 7).splitlines()
    assert lines.index("| quality-gates stop | 1 | 2000 | 2000 | 2.0 |") < lines.index("| guard-bash.py | 4 | 30 | 40 | 0.1 |")


def test_an_empty_section_says_none() -> None:
    assert render(_usage(), NO_GATES, 7).splitlines().count("None.") == 6


def test_main_prints_the_report_of_the_given_folders(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stamp: str = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    transcript: Path = tmp_path / "projects" / "-home-me-app" / "s1.jsonl"
    transcript.parent.mkdir(parents=True)
    records: list[dict[str, object]] = [{"type": "user", "timestamp": stamp}, {"type": "cost-state", "totalCostUSD": 1.0, "modelUsage": {OPUS: {"costUSD": 1.0}}}]
    transcript.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    assert main(["--days", "3", "--projects", str(tmp_path / "projects"), "--data", str(tmp_path / "data")]) == 0
    printed: list[str] = capsys.readouterr().out.splitlines()
    assert printed[0] == "# Harness stats, last 3 days"
    assert f"| {stamp[:10]} | 1 | 1.00 | opus-5-5 1.00 |" in printed
