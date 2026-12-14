"""Reads Claude Code transcripts into one usage summary: session costs, context buckets, agents, hook times and review triage."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

type Rates = tuple[float, float, float, float, float]

PRICES: dict[str, Rates] = {
    "claude-opus-5-5": (4, 5, 8, 0.2, 20),
    "claude-fable-5-2": (8, 10, 16, 0.2, 40),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.1, 10),
    "claude-haiku-5-5": (0.1, 0.125, 0.2, 0.01, 0.5),
}
LONG_PRICES: dict[str, Rates] = {"claude-haiku-5-5": (0.5, 0.625, 1, 0.05, 2.5)}
LONG_PROMPT: int = 100_000
MIN_STAMPS: int = 2
BUCKETS: tuple[tuple[int, str], ...] = ((100_000, "0-100k"), (200_000, "100-200k"), (300_000, "200-300k"), (400_000, "300-400k"))
TOP_BUCKET: str = "400k+"
HOOK_EVENT: re.Pattern[str] = re.compile(r'bin/hook" (\S+)')
SCRIPT: re.Pattern[str] = re.compile(r"[\w-]+\.py")
TRIAGE: re.Pattern[str] = re.compile(r"\s*(?:[-*]\s*)?`?[\w./-]+:\d+(?:-\d+)?`?\s*:\s*(accepted|rejected)\s*:")


@dataclass(frozen=True, slots=True)
class Session:
    """The cost of one transcript, taken from its last cost-state record."""

    day: str
    project: str
    is_eval: bool
    cost_usd: float
    cost_by_model: dict[str, float]


@dataclass(frozen=True, slots=True)
class Agents:
    """How many subagent runs of one type happened, and what they cost and took."""

    runs: int
    cost_usd: float
    seconds: float


@dataclass(frozen=True, slots=True)
class Usage:
    """The usage read from a set of transcripts."""

    sessions: tuple[Session, ...]
    context_cost: dict[str, tuple[int, float]]
    agents: dict[str, Agents]
    hook_ms: dict[str, list[int]]
    triage: dict[str, int]


@dataclass(slots=True)
class _Totals:
    sessions: list[Session] = field(default_factory=list)
    context_cost: dict[str, tuple[int, float]] = field(default_factory=dict)
    agents: dict[str, Agents] = field(default_factory=dict)
    hook_ms: dict[str, list[int]] = field(default_factory=dict)
    triage: dict[str, int] = field(default_factory=dict)


class _Tokens(NamedTuple):
    uncached: int
    write_5m: int
    write_1h: int
    read: int
    output: int

    @property
    def prompt(self) -> int:
        return self.uncached + self.read + self.write_5m + self.write_1h


def request_cost(model: str, usage: Mapping[str, object]) -> float:
    """Return the USD cost of one request, or 0.0 for a model that is not in the price list."""
    tokens = _tokens(usage)
    rates = _rates(model, tokens.prompt)
    if rates is None:
        return 0.0
    uncached_price, write_5m_price, write_1h_price, read_price, output_price = rates
    total = (
        tokens.uncached * uncached_price
        + tokens.write_5m * write_5m_price
        + tokens.write_1h * write_1h_price
        + tokens.read * read_price
        + tokens.output * output_price
    )
    return total / 1_000_000


def hook_name(command: str) -> str:
    """Return the name a hook command is known by in the usage summary."""
    event = HOOK_EVENT.search(command)
    if event is not None:
        return f"quality-gates {event.group(1)}"
    if "ai-memory" in command:
        return "ai-memory"
    script = SCRIPT.search(command)
    if script is not None:
        return script.group(0)
    return next(iter(command.split()), "")


def read_usage(root: Path, since: date) -> Usage:
    """Read every transcript under root that starts on or after since and summarise it."""
    totals = _Totals()
    cutoff = since.isoformat()
    for path in sorted(root.glob("*/*.jsonl")):
        records = json_records(path)
        day = _day(records)
        if day is None or day < cutoff:
            continue
        project = path.parent.name
        is_eval = project.startswith("-tmp-")
        session = _session(records, day, project, is_eval=is_eval)
        if session is not None:
            totals.sessions.append(session)
        if is_eval:
            continue
        _add_context(totals, records)
        _add_triage(totals, records)
        _add_hooks(totals, records)
        _add_agents(totals, path)
    return Usage(
        sessions=tuple(totals.sessions),
        context_cost=totals.context_cost,
        agents=totals.agents,
        hook_ms=totals.hook_ms,
        triage=totals.triage,
    )


def _rates(model: str, prompt: int) -> Rates | None:
    if prompt > LONG_PROMPT and model in LONG_PRICES:
        return LONG_PRICES[model]
    return PRICES.get(model)


def _count(values: Mapping[str, object], key: str) -> int:
    value = values.get(key)
    return value if isinstance(value, int) else 0


def _tokens(usage: Mapping[str, object]) -> _Tokens:
    creation: object = usage.get("cache_creation")
    if isinstance(creation, dict):
        write_5m = _count(creation, "ephemeral_5m_input_tokens")
        write_1h = _count(creation, "ephemeral_1h_input_tokens")
    else:
        write_5m = _count(usage, "cache_creation_input_tokens")
        write_1h = 0
    return _Tokens(
        uncached=_count(usage, "input_tokens"),
        write_5m=write_5m,
        write_1h=write_1h,
        read=_count(usage, "cache_read_input_tokens"),
        output=_count(usage, "output_tokens"),
    )


def json_records(path: Path) -> list[dict[str, object]]:
    """The JSON objects of a JSON Lines file, skipping lines that are not one; empty when the file cannot be read."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return []
    return [record for line in text.splitlines() if (record := _parse_line(line)) is not None]


def _parse_line(line: str) -> dict[str, object] | None:
    try:
        record: object = json.loads(line)
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


def _day(records: list[dict[str, object]]) -> str | None:
    stamps: list[str] = [stamp for record in records if isinstance(stamp := record.get("timestamp"), str)]
    return stamps[0][:10] if stamps else None


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _session(records: list[dict[str, object]], day: str, project: str, *, is_eval: bool) -> Session | None:
    states = [record for record in records if record.get("type") == "cost-state"]
    if not states:
        return None
    last = states[-1]
    models: object = last.get("modelUsage")
    by_model: dict[str, float] = {}
    if isinstance(models, dict):
        by_model = {name: _number(entry.get("costUSD")) for name, entry in models.items() if isinstance(entry, dict)}
    return Session(
        day=day,
        project=project,
        is_eval=is_eval,
        cost_usd=_number(last.get("totalCostUSD")),
        cost_by_model=by_model,
    )


def _requests(records: list[dict[str, object]]) -> dict[str, tuple[str, dict[str, object], bool]]:
    requests: dict[str, tuple[str, dict[str, object], bool]] = {}
    for record in records:
        message = record.get("message")
        if record.get("type") != "assistant" or not isinstance(message, dict):
            continue
        message_id, model, usage = message.get("id"), message.get("model"), message.get("usage")
        if isinstance(message_id, str) and isinstance(model, str) and isinstance(usage, dict) and message_id not in requests:
            requests[message_id] = (model, usage, record.get("isSidechain") is True)
    return requests


def _bucket(prompt: int) -> str:
    for limit, label in BUCKETS:
        if prompt < limit:
            return label
    return TOP_BUCKET


def _add_context(totals: _Totals, records: list[dict[str, object]]) -> None:
    for model, usage, sidechain in _requests(records).values():
        if sidechain or model not in PRICES:
            continue
        bucket = _bucket(_tokens(usage).prompt)
        count, cost = totals.context_cost.get(bucket, (0, 0.0))
        totals.context_cost[bucket] = (count + 1, cost + request_cost(model, usage))


def _texts(record: dict[str, object]) -> list[str]:
    message = record.get("message")
    content: object = message.get("content") if record.get("type") == "assistant" and isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [text for block in content if isinstance(block, dict) and block.get("type") == "text" and isinstance(text := block.get("text"), str)]


def _verdicts(record: dict[str, object]) -> list[str]:
    return [match.group(1) for text in _texts(record) for line in text.splitlines() if (match := TRIAGE.match(line)) is not None]


def _add_triage(totals: _Totals, records: list[dict[str, object]]) -> None:
    for record in records:
        for verdict in _verdicts(record):
            totals.triage[verdict] = totals.triage.get(verdict, 0) + 1


def _hook_runs(record: dict[str, object]) -> list[dict[str, object]]:
    if record.get("type") == "attachment":
        attachment = record.get("attachment")
        return [attachment] if isinstance(attachment, dict) else []
    if record.get("type") == "system" and record.get("subtype") == "stop_hook_summary":
        infos = record.get("hookInfos")
        return [info for info in infos if isinstance(info, dict)] if isinstance(infos, list) else []
    return []


def _add_hooks(totals: _Totals, records: list[dict[str, object]]) -> None:
    for record in records:
        for run in _hook_runs(record):
            command = run.get("command")
            duration = run.get("durationMs")
            if isinstance(command, str) and isinstance(duration, int):
                totals.hook_ms.setdefault(hook_name(command), []).append(duration)


def _agent_type(path: Path) -> str:
    try:
        meta: object = json.loads((path.parent / f"{path.stem}.meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "unknown"
    agent_type = meta.get("agentType") if isinstance(meta, dict) else None
    return agent_type if isinstance(agent_type, str) else "unknown"


def _seconds(records: list[dict[str, object]]) -> float:
    stamps = [stamp for record in records if isinstance(stamp := record.get("timestamp"), str)]
    if len(stamps) < MIN_STAMPS:
        return 0.0
    try:
        return (datetime.fromisoformat(stamps[-1]) - datetime.fromisoformat(stamps[0])).total_seconds()
    except (ValueError, TypeError):
        return 0.0


def _add_agents(totals: _Totals, transcript: Path) -> None:
    folder = transcript.with_suffix("") / "subagents"
    for path in sorted(folder.glob("agent-*.jsonl")):
        records = json_records(path)
        cost: float = sum(request_cost(model, usage) for model, usage, _ in _requests(records).values())
        agent_type = _agent_type(path)
        previous = totals.agents.get(agent_type, Agents(runs=0, cost_usd=0.0, seconds=0.0))
        totals.agents[agent_type] = Agents(
            runs=previous.runs + 1,
            cost_usd=previous.cost_usd + cost,
            seconds=previous.seconds + _seconds(records),
        )

