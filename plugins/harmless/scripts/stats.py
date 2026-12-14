"""Print the weekly harness report from the transcripts and the quality-gates logs."""

import argparse
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from stats_gates import Gates, read_gates
from stats_transcripts import BUCKETS, TOP_BUCKET, Session, Usage, read_usage

DEFAULT_PROJECTS: Path = Path.home() / ".claude" / "projects"
DEFAULT_DATA: Path = Path.home() / ".claude" / "plugins" / "data"
BUCKET_ORDER: tuple[str, ...] = (*(label for _, label in BUCKETS), TOP_BUCKET)
DAY_HEADER: str = "| Day | Sessions | Cost (USD) | By model |"
CONTEXT_HEADER: str = "| Context | Requests | Cost (USD) | Share |"
SUBAGENT_HEADER: str = "| Type | Runs | Cost (USD) | Hours |"
STOP_HEADER: str = "| Rule | Main stops | Subagent stops | Longest loop |"
RELEASED_HEADER: str = "| Rule | Releases | Top file |"
HOOK_HEADER: str = "| Hook | Calls | p50 ms | p95 ms | Total s |"


def render(usage: Usage, gates: Gates, days: int) -> str:
    """Render the report of the last days as Markdown."""
    lines: list[str] = [f"# Harness stats, last {days} days", ""]
    sections = (
        _cost_per_day(usage),
        _context(usage),
        _subagents(usage),
        _stop_gate(gates),
        _released(gates),
        _triage(usage),
        _hooks(usage),
    )
    for section in sections:
        lines.extend(section)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Print the report of the last --days days and return 0."""
    parser = argparse.ArgumentParser(description="Print the weekly harness report.")
    parser.add_argument("--days", type=int, default=7, help="how many days back to report")
    parser.add_argument("--projects", type=Path, default=DEFAULT_PROJECTS, help="folder with the transcripts")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="folder with the plugin data")
    args: argparse.Namespace = parser.parse_args(argv)
    since = datetime.now(UTC).date() - timedelta(days=args.days)
    print(render(read_usage(args.projects, since), read_gates(args.data, since), args.days), end="")
    return 0


def _section(title: str, body: list[str]) -> list[str]:
    return [f"## {title}", "", *body, ""]


def _table(header: str, rows: list[str]) -> list[str]:
    if not rows:
        return ["None."]
    separator = "|" + "---|" * (header.count("|") - 1)
    return [header, separator, *rows]


def _cost_per_day(usage: Usage) -> list[str]:
    by_day: defaultdict[str, list[Session]] = defaultdict(list)
    evals: list[Session] = []
    for session in usage.sessions:
        if session.is_eval:
            evals.append(session)
        else:
            by_day[session.day].append(session)
    rows = [_day_row(day, by_day[day]) for day in sorted(by_day)]
    body = _table(DAY_HEADER, rows)
    if evals:
        body += ["", f"Evals: {len(evals)} sessions, {sum(s.cost_usd for s in evals):.2f} USD"]
    return _section("Cost per day", body)


def _day_row(day: str, sessions: list[Session]) -> str:
    models: defaultdict[str, float] = defaultdict(float)
    for session in sessions:
        for model, cost in session.cost_by_model.items():
            models[model] += cost
    ranked = sorted(models.items(), key=lambda item: item[1], reverse=True)
    by_model = ", ".join(f"{model.removeprefix('claude-')} {cost:.2f}" for model, cost in ranked)
    total = sum(session.cost_usd for session in sessions)
    return f"| {day} | {len(sessions)} | {total:.2f} | {by_model} |"


def _share(part: float, total: float) -> float:
    return part / total * 100 if total else 0.0


def _context(usage: Usage) -> list[str]:
    present: list[tuple[str, tuple[int, float]]] = [(bucket, usage.context_cost[bucket]) for bucket in BUCKET_ORDER if bucket in usage.context_cost]
    total = sum(cost for _, (_, cost) in present)
    rows = [f"| {bucket} | {count} | {cost:.2f} | {_share(cost, total):.0f}% |" for bucket, (count, cost) in present]
    return _section("Main chat cost by context size", _table(CONTEXT_HEADER, rows))


def _subagents(usage: Usage) -> list[str]:
    ranked = sorted(usage.agents.items(), key=lambda item: item[1].cost_usd, reverse=True)
    rows = [f"| {name} | {agents.runs} | {agents.cost_usd:.2f} | {agents.seconds / 3600:.2f} |" for name, agents in ranked]
    return _section("Subagents", _table(SUBAGENT_HEADER, rows))


def _stops(gates: Gates, rule: str, side: str) -> int:
    return gates.blocks.get((rule, side), 0)


def _stop_gate(gates: Gates) -> list[str]:
    rules = sorted(
        {rule for rule, _ in gates.blocks},
        key=lambda rule: (-_stops(gates, rule, "main") - _stops(gates, rule, "subagent"), rule),
    )
    rows = [
        f"| {rule} | {_stops(gates, rule, 'main')} | {_stops(gates, rule, 'subagent')} | {gates.longest_loop.get(rule, 0)} |"
        for rule in rules
    ]
    return _section("Stop gate", _table(STOP_HEADER, rows))


def _released(gates: Gates) -> list[str]:
    ranked = sorted(gates.released.items(), key=lambda item: sum(item[1].values()), reverse=True)
    rows: list[str] = []
    for rule, files in ranked:
        file, count = files.most_common(1)[0]
        rows.append(f"| {rule} | {sum(files.values())} | {file} ({count}) |")
    return _section("Released violations", _table(RELEASED_HEADER, rows))


def _triage(usage: Usage) -> list[str]:
    if not usage.triage:
        return _section("Design review triage", ["No triage lines."])
    accepted = usage.triage.get("accepted", 0)
    total = accepted + usage.triage.get("rejected", 0)
    line = f"Accepted {accepted} of {total} findings ({_share(accepted, total):.0f}%)."
    return _section("Design review triage", [line])


def _hook_row(hook: str, values: list[int]) -> str:
    ordered = sorted(values)
    count = len(ordered)
    p50 = ordered[count // 2]
    p95 = ordered[min(count - 1, int(count * 0.95))]
    return f"| {hook} | {count} | {p50} | {p95} | {sum(ordered) / 1000:.1f} |"


def _hooks(usage: Usage) -> list[str]:
    timed = [(hook, values) for hook, values in usage.hook_ms.items() if values]
    timed.sort(key=lambda item: sum(item[1]), reverse=True)
    rows = [_hook_row(hook, values) for hook, values in timed[:10]]
    return _section("Hooks", _table(HOOK_HEADER, rows))


if __name__ == "__main__":
    raise SystemExit(main())
