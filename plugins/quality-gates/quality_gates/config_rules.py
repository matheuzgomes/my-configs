"""Which way a change to a gate setting goes: looser, stricter, neither, or unknown.

The first pattern that matches a key decides. A key no pattern names under `tool.` is unknown, so the
guard asks the developer; keys outside any tool's table (project metadata, build settings) are neutral.
"""

import re
from collections.abc import Callable
from enum import StrEnum
from fnmatch import fnmatchcase
from functools import partial


class Change(StrEnum):
    """The direction of one setting's change."""

    LOOSEN = "loosen"
    TIGHTEN = "tighten"
    NEUTRAL = "neutral"
    UNKNOWN = "unknown"


type Comparator = Callable[[object, object], Change]

TRUE_WORDS = frozenset({"true", "1", "yes", "on"})
SEPARATORS = re.compile(r"[\n,]")
SEVERITIES = ("none", "information", "warning", "error")
PYREFLY_SEVERITIES = ("ignore", "info", "warn", "error")
CHECKING_MODES = ("off", "basic", "standard", "strict", "recommended", "all")
FOLLOW_IMPORTS = ("skip", "silent", "normal", "error")


def _direction(delta: float) -> Change:
    if delta > 0:
        return Change.LOOSEN
    return Change.TIGHTEN if delta < 0 else Change.NEUTRAL


def _items(value: object) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, list):
        return {str(item) for item in value}
    return {part.strip() for part in SEPARATORS.split(str(value)) if part.strip()}


def more_is_looser(before: object, after: object) -> Change:
    """An exclusion list: an added entry loosens, a removed one tightens."""
    old, new = _items(before), _items(after)
    if new - old:
        return Change.LOOSEN
    return Change.TIGHTEN if old - new else Change.NEUTRAL


def fewer_is_looser(before: object, after: object) -> Change:
    """A selection list: a removed entry loosens, an added one tightens."""
    return more_is_looser(after, before)


def _number(value: object) -> float | None:
    try:
        return float(str(value))
    except ValueError:
        return None


def higher_is_looser(default: float | None = None) -> Comparator:
    """A maximum: raising it loosens. A missing value counts as the tool's default, when known."""

    def compare(before: object, after: object) -> Change:
        old = default if before is None else _number(before)
        new = default if after is None else _number(after)
        if old is None or new is None:
            return Change.UNKNOWN
        return _direction(new - old)

    return compare


def lower_is_looser(default: float | None = None) -> Comparator:
    """A minimum: lowering it loosens."""
    higher = higher_is_looser(default)
    return lambda before, after: higher(after, before)


def _flag(value: object) -> bool:
    return str(value).strip().lower() in TRUE_WORDS


def true_is_looser(before: object, after: object) -> Change:
    """A switch that turns a check off, such as ignore_errors."""
    return _direction(int(_flag(after)) - int(_flag(before)))


def false_is_looser(before: object, after: object) -> Change:
    """A switch that turns a check on, such as disallow_untyped_defs."""
    return true_is_looser(after, before)


def ranked(levels: tuple[str, ...]) -> Comparator:
    """A level from loosest to strictest; true and false stand for the strictest and the loosest."""
    return partial(_ranked_change, levels)


def _ranked_change(levels: tuple[str, ...], before: object, after: object) -> Change:
    old, new = _level(levels, before), _level(levels, after)
    if old is None or new is None:
        return Change.UNKNOWN
    return _direction(old - new)


def _level(levels: tuple[str, ...], value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return len(levels) - 1 if value else 0
    text = str(value).strip().lower()
    return levels.index(text) if text in levels else None


def presence(_before: object, after: object) -> Change:
    """A contract or hook: removing it loosens, adding it tightens."""
    return Change.LOOSEN if after is None else Change.TIGHTEN


def neutral(_before: object, _after: object) -> Change:
    """A setting that does not weaken any check."""
    return Change.NEUTRAL


def unknown(_before: object, _after: object) -> Change:
    """A setting the guard cannot judge: the developer decides."""
    return Change.UNKNOWN


RUFF_RULES: list[tuple[str, Comparator]] = [
    ("tool.ruff.lint.select", fewer_is_looser),
    ("tool.ruff.lint.extend-select", fewer_is_looser),
    ("tool.ruff.include", fewer_is_looser),
    ("tool.ruff.extend-include", fewer_is_looser),
    ("tool.ruff.lint.ignore", more_is_looser),
    ("tool.ruff.lint.extend-ignore", more_is_looser),
    ("tool.ruff.lint.per-file-ignores.*", more_is_looser),
    ("tool.ruff.lint.extend-per-file-ignores.*", more_is_looser),
    ("tool.ruff.exclude", more_is_looser),
    ("tool.ruff.extend-exclude", more_is_looser),
    ("tool.ruff.lint.exclude", more_is_looser),
    ("tool.ruff.lint.flake8-bugbear.extend-immutable-calls", more_is_looser),
    ("tool.ruff.lint.pylint.allow-magic-value-types", more_is_looser),
    ("tool.ruff.lint.allowed-confusables", more_is_looser),
    ("tool.ruff.lint.pylint.max-*", higher_is_looser()),
    ("tool.ruff.lint.mccabe.max-complexity", higher_is_looser()),
    ("tool.ruff.line-length", higher_is_looser()),
    ("tool.ruff.lint.pycodestyle.max-*", higher_is_looser()),
    ("tool.ruff.format.*", neutral),
    ("tool.ruff.lint.isort.*", neutral),
    ("tool.ruff.lint.*fixable", neutral),
    ("tool.ruff.lint.preview", neutral),
    ("tool.ruff.preview", neutral),
    ("tool.ruff.target-version", neutral),
    ("tool.ruff.src", neutral),
    ("tool.ruff.indent-width", neutral),
    ("tool.ruff.fix", neutral),
    ("tool.ruff.unsafe-fixes", neutral),
    ("tool.ruff.show-fixes", neutral),
    ("tool.ruff.output-format", neutral),
    ("tool.ruff.cache-dir", neutral),
    ("tool.ruff.required-version", neutral),
    ("tool.ruff.namespace-packages", neutral),
]
COMPLEXITY_RULES: list[tuple[str, Comparator]] = [
    ("tool.complexipy.max-complexity-allowed", higher_is_looser(15)),
    ("tool.complexipy.exclude", more_is_looser),
]
COVERAGE_RULES: list[tuple[str, Comparator]] = [
    ("tool.coverage.report.fail_under", lower_is_looser(0)),
    ("tool.coverage.run.omit", more_is_looser),
    ("tool.coverage.report.omit", more_is_looser),
    ("tool.coverage.report.exclude_lines", more_is_looser),
    ("tool.coverage.report.exclude_also", more_is_looser),
    ("tool.coverage.report.partial_branches", more_is_looser),
    ("tool.coverage.run.branch", false_is_looser),
    ("tool.coverage.report.show_missing", neutral),
    ("tool.coverage.report.skip_covered", neutral),
    ("tool.coverage.report.skip_empty", neutral),
    ("tool.coverage.report.precision", neutral),
    ("tool.coverage.report.sort", neutral),
    ("tool.coverage.html.*", neutral),
    ("tool.coverage.xml.*", neutral),
    ("tool.coverage.json.*", neutral),
    ("tool.coverage.paths.*", neutral),
    ("tool.coverage.run.parallel", neutral),
    ("tool.coverage.run.concurrency", neutral),
    ("tool.coverage.run.data_file", neutral),
    ("tool.coverage.run.relative_files", neutral),
]
MYPY_RULES: list[tuple[str, Comparator]] = [
    ("tool.mypy.overrides.*.@", neutral),
    ("tool.mypy.overrides.*.module", neutral),
    ("tool.mypy*.strict", false_is_looser),
    ("tool.mypy*.strict_*", false_is_looser),
    ("tool.mypy*.disallow_*", false_is_looser),
    ("tool.mypy*.warn_*", false_is_looser),
    ("tool.mypy*.check_untyped_defs", false_is_looser),
    ("tool.mypy*.no_implicit_optional", false_is_looser),
    ("tool.mypy*.no_implicit_reexport", false_is_looser),
    ("tool.mypy*.extra_checks", false_is_looser),
    ("tool.mypy*.local_partial_types", false_is_looser),
    ("tool.mypy*.ignore_missing_imports", true_is_looser),
    ("tool.mypy*.ignore_errors", true_is_looser),
    ("tool.mypy*.allow_*", true_is_looser),
    ("tool.mypy*.implicit_optional", true_is_looser),
    ("tool.mypy*.implicit_reexport", true_is_looser),
    ("tool.mypy*.follow_imports", ranked(FOLLOW_IMPORTS)),
    ("tool.mypy*.disable_error_code", more_is_looser),
    ("tool.mypy*.enable_error_code", fewer_is_looser),
    ("tool.mypy.python_version", neutral),
    ("tool.mypy.plugins", neutral),
    ("tool.mypy.mypy_path", neutral),
    ("tool.mypy.cache_dir", neutral),
    ("tool.mypy.pretty", neutral),
    ("tool.mypy.show_*", neutral),
    ("tool.mypy.color_output", neutral),
    ("tool.mypy.error_summary", neutral),
    ("tool.mypy.namespace_packages", neutral),
    ("tool.mypy.explicit_package_bases", neutral),
]
PYRIGHT_RULES: list[tuple[str, Comparator]] = [
    ("tool.*pyright.typeCheckingMode", ranked(CHECKING_MODES)),
    ("tool.*pyright.report*", ranked(SEVERITIES)),
    ("tool.*pyright.strict", fewer_is_looser),
    ("tool.*pyright.include", fewer_is_looser),
    ("tool.*pyright.exclude", more_is_looser),
    ("tool.*pyright.ignore", more_is_looser),
    ("tool.*pyright.enableTypeIgnoreComments", true_is_looser),
    ("tool.*pyright.pythonVersion", neutral),
    ("tool.*pyright.pythonPlatform", neutral),
    ("tool.*pyright.venvPath", neutral),
    ("tool.*pyright.venv", neutral),
    ("tool.*pyright.extraPaths", neutral),
    ("tool.pyrefly.errors.*", ranked(PYREFLY_SEVERITIES)),
    ("tool.pyrefly.project-excludes", more_is_looser),
    ("tool.pyrefly.project-includes", fewer_is_looser),
    ("tool.pyrefly.python-version", neutral),
    ("tool.pyrefly.python-platform", neutral),
    ("tool.pyrefly.search-path", neutral),
    ("tool.pyrefly.python-interpreter", neutral),
    ("tool.pyrefly.site-package-path", neutral),
]
IMPORT_LINTER_RULES: list[tuple[str, Comparator]] = [
    ("tool.importlinter.contracts.*.@", presence),
    ("tool.importlinter.contracts.*.ignore_imports", more_is_looser),
    ("tool.importlinter.contracts.*.forbidden_modules", fewer_is_looser),
    ("tool.importlinter.contracts.*.name", neutral),
    ("tool.importlinter.contracts.*.id", neutral),
]
PRE_COMMIT_RULES: list[tuple[str, Comparator]] = [
    ("precommit.repos.*.hooks.*.@", presence),
    ("precommit.repos.*.hooks.*.id", neutral),
    ("precommit.repos.*.hooks.*.name", neutral),
    ("precommit.repos.*.hooks.*.additional_dependencies", neutral),
    ("precommit.repos.*.@", neutral),
    ("precommit.repos.*.repo", neutral),
    ("precommit.repos.*.rev", neutral),
    ("precommit.*", unknown),
]
SETTINGS_RULES: list[tuple[str, Comparator]] = [
    ("settings.disableAllHooks", true_is_looser),
    ("settings.enabledPlugins.quality-gates*", false_is_looser),
    ("settings.hooks*", unknown),
    ("settings.*", neutral),
]
PYTEST_RULES: list[tuple[str, Comparator]] = [
    ("tool.pytest.ini_options.addopts", unknown),
    ("tool.pytest.ini_options.filterwarnings", unknown),
    ("tool.pytest.ini_options.testpaths", unknown),
    ("tool.pytest.ini_options.python_files", unknown),
    ("tool.pytest.*", neutral),
]
NEUTRAL_TOOLS = (
    "black", "bumpversion", "cibuildwheel", "commitizen", "flit", "hatch", "isort", "maturin",
    "pdm", "poetry", "scikit-build", "semantic_release", "setuptools", "setuptools_scm", "towncrier", "uv",
)
RULES: list[tuple[str, Comparator]] = [
    *RUFF_RULES,
    *COMPLEXITY_RULES,
    *COVERAGE_RULES,
    *MYPY_RULES,
    *PYRIGHT_RULES,
    *IMPORT_LINTER_RULES,
    *PRE_COMMIT_RULES,
    *SETTINGS_RULES,
    *PYTEST_RULES,
    *((f"tool.{name}.*", neutral) for name in NEUTRAL_TOOLS),
    ("tool.*", unknown),
    ("*", neutral),
]


def judge(key: str, before: object, after: object) -> Change:
    """The direction of the change to one key; None stands for a missing key."""
    comparator = next(rule for pattern, rule in RULES if fnmatchcase(key, pattern))
    return comparator(before, after)


def compare(before: dict[str, object], after: dict[str, object]) -> dict[Change, list[str]]:
    """Every changed key, grouped by direction."""
    grouped: dict[Change, list[str]] = {change: [] for change in Change}
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old != new:
            grouped[judge(key, old, new)].append(key)
    return grouped
