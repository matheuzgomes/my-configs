"""Ruff on the changed lines: the repository's config and the gate's own, the union of both."""

import re
from dataclasses import dataclass
from pathlib import Path

from quality_gates import repo, source, tools
from quality_gates.violation import Violation

FALLBACK = Path(__file__).resolve().parents[1] / "config" / "ruff.toml"
RUFF_CONFIG_NAMES = (".ruff.toml", "ruff.toml", "pyproject.toml")
FUNCTION_RULES = frozenset({"PLR0911", "PLR0912", "PLR0913", "PLR0915", "C901"})
UNFINISHED_FILE_RULES = frozenset({"F401", "F811", "F821", "F841", "E402", "I001"})
LAYOUT_RULE = re.compile(r"E[1235]\d\d|W\d+")
HARDCODED_RULE = "S105"
CODE_VALUE = re.compile(r"""=\s*["'][A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+["']\s*$""")
FLAG_HINT = "make the flag keyword-only with `*`, or split the function"
ZONE_NOTE = "; this changes behaviour where the value meets text or another zone (SQL, names, comparisons), so report the change"
HINTS = {
    "ARG002": "mark the override with typing.override, or drop the unused argument",
    "DTZ001": "pass tzinfo=UTC so the datetime is timezone-aware" + ZONE_NOTE,
    "DTZ005": "use datetime.now(UTC) instead of a naive now()" + ZONE_NOTE,
    "DTZ007": "follow strptime with .replace(tzinfo=UTC), or parse a format with %z" + ZONE_NOTE,
    "FBT001": FLAG_HINT,
    "FBT002": FLAG_HINT,
    "FBT003": "pass the boolean by keyword, for example flag=True",
    "BLE001": "catch the specific exception types the call raises",
    "PLR2004": "name the value as a module constant",
    "S101": "raise a specific exception instead of asserting",
    "TRY003": "move the message into a custom exception class",
    "EM101": "assign the message to a variable first, then raise with it",
    "EM102": "assign the message to a variable first, then raise with it",
    "PLR0913": "group related parameters into a dataclass",
}


@dataclass(frozen=True, slots=True)
class Finding:
    """One ruff finding."""

    code: str
    row: int
    message: str


def deferred_to_stop(rule: str) -> bool:
    """Whether a rule judges the finished file, so only the stop checks it.

    An import the next edit will use, a name the next edit will define, and the layout the formatter
    will fix are not faults in the middle of a change.
    """
    return rule in UNFINISHED_FILE_RULES or LAYOUT_RULE.fullmatch(rule) is not None


def repository_config(path: Path) -> Path | None:
    """The ruff config that governs the file in its repository, if the repository has one."""
    for folder in repo.ancestors(path):
        found = next((candidate for candidate in _candidates(folder) if _configures_ruff(candidate)), None)
        if found:
            return found
    return None


def _candidates(folder: Path) -> list[Path]:
    return [folder / name for name in RUFF_CONFIG_NAMES if (folder / name).is_file()]


def _configures_ruff(candidate: Path) -> bool:
    if candidate.name != "pyproject.toml":
        return True
    tool = repo.read_toml(candidate).get("tool")
    return isinstance(tool, dict) and isinstance(tool.get("ruff"), dict)


def findings(path: Path, text: str) -> list[Finding]:
    """The union of the findings under the repository's config and under the gate's own."""
    configs = [config for config in (repository_config(path), FALLBACK) if config]
    found: dict[tuple[str, int], Finding] = {}
    for config in configs:
        for row in tools.ruff(path, text, config) or []:
            if row["code"]:
                finding = Finding(row["code"], row["location"]["row"], row["message"])
                found.setdefault((finding.code, finding.row), finding)
    return list(found.values())


def lint(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Ruff findings the session introduced.

    A finding counts when its line changed. A function-level finding (too many returns, arguments or
    statements) counts when the function changed and did not already have it.
    """
    current = findings(path, after)
    heads = source.by_head(source.functions(source.parse(after)))
    kept = [finding for finding in current if finding.code not in FUNCTION_RULES and finding.row in changed]
    scoped = [finding for finding in current if finding.code in FUNCTION_RULES and _changed_function(heads.get(finding.row), changed)]
    if scoped:
        legacy = _function_findings(path, before)
        kept += [finding for finding in scoped if (finding.code, heads[finding.row].qualname) not in legacy]
    lines = after.splitlines()
    return [_violation(path, finding, lines, heads) for finding in kept if not _names_a_code(finding, lines)]


def _names_a_code(finding: Finding, lines: list[str]) -> bool:
    """Whether a hardcoded-password finding sits on a constant whose value is an UPPER_SNAKE code, such as an error code."""
    return finding.code == HARDCODED_RULE and 0 < finding.row <= len(lines) and CODE_VALUE.search(lines[finding.row - 1]) is not None


def _changed_function(function: source.Function | None, changed: frozenset[int]) -> bool:
    return function is not None and function.touches(changed)


def _function_findings(path: Path, before: str) -> set[tuple[str, str]]:
    if not before:
        return set()
    heads = source.by_head(source.functions(source.parse(before)))
    return {
        (finding.code, heads[finding.row].qualname)
        for finding in findings(path, before)
        if finding.code in FUNCTION_RULES and finding.row in heads
    }


def _violation(path: Path, finding: Finding, lines: list[str], heads: dict[int, source.Function]) -> Violation:
    function = heads.get(finding.row)
    if finding.code in FUNCTION_RULES and function:
        anchor = function.qualname
    else:
        anchor = lines[finding.row - 1].strip() if 0 < finding.row <= len(lines) else str(finding.row)
    return Violation(str(path), finding.row, finding.code, _message(finding), anchor)


def _message(finding: Finding) -> str:
    hint = HINTS.get(finding.code)
    return f"{finding.message}. Fix: {hint}" if hint else finding.message
