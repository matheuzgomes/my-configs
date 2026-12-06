"""Cognitive complexity ratchet: a new or worsened function stays within the limit."""

from pathlib import Path

from quality_gates import repo, source, tools
from quality_gates.violation import Violation

LIMIT = 8
RULE = "cognitive-complexity"
CONFIG_NAMES = ("complexipy.toml", ".complexipy.toml")
LIMIT_KEY = "max-complexity-allowed"


def limit_for(path: Path) -> int:
    """The gate's limit, or the repository's when the repository is stricter."""
    configured = [value for value in map(_configured_limit, repo.ancestors(path)) if value is not None]
    return min([LIMIT, *configured[:1]])


def _configured_limit(folder: Path) -> int | None:
    tables: list[object] = [repo.read_toml(folder / name) for name in CONFIG_NAMES]
    tool = repo.read_toml(folder / "pyproject.toml").get("tool")
    tables.append(tool.get("complexipy") if isinstance(tool, dict) else None)
    values = [table[LIMIT_KEY] for table in tables if isinstance(table, dict) and isinstance(table.get(LIMIT_KEY), int)]
    return values[0] if values else None


def cognitive(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Functions the session added above the limit, or pushed further above it."""
    current = source.functions(source.parse(after))
    touched = [function for function in current if function.touches(changed)]
    if not touched:
        return []
    measured = tools.complexity({"before.py": before, "after.py": after})
    if measured is None:
        return []
    now = _by_qualname(current, measured["after.py"])
    was = _by_qualname(source.functions(source.parse(before)), measured["before.py"])
    limit = limit_for(path)
    return [
        _violation(path, function, (now[function.qualname], was.get(function.qualname)), limit)
        for function in touched
        if _worse(now.get(function.qualname), was.get(function.qualname), limit)
    ]


def _by_qualname(found: list[source.Function], scores: dict[int, int]) -> dict[str, int]:
    measured: dict[str, int] = {}
    for function in found:
        if function.start in scores:
            measured[function.qualname] = max(scores[function.start], measured.get(function.qualname, 0))
    return measured


def _worse(now: int | None, was: int | None, limit: int) -> bool:
    return now is not None and now > limit and (was is None or now > was)


def _violation(path: Path, function: source.Function, scores: tuple[int, int | None], limit: int) -> Violation:
    now, was = scores
    history = "new function" if was is None else f"was {was}"
    message = f"cognitive complexity {now} exceeds {limit} ({history}): split the function or flatten its branches"
    return Violation(str(path), function.start, RULE, message, function.qualname)
