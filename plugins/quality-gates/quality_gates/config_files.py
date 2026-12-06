"""Gate config files: which ones the guard watches, and their settings as flat dotted keys.

Every tool's settings land under the key they would have in pyproject.toml (`tool.ruff.lint.select`,
`tool.coverage.report.fail_under`), whatever file holds them. A list of tables becomes one entry per
row, named by the row's id, name, module or repo, with an `@` key that marks the row's presence.
"""

import configparser
import functools
import json
import re
import tomllib
from collections import Counter
from enum import StrEnum
from pathlib import Path

from quality_gates import environment

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
PRESENCE = "@"
IDENTITY_FIELDS = ("id", "name", "module", "repo")
RUFF_TOP_LEVEL = frozenset({
    "analyze", "builtins", "cache-dir", "exclude", "extend", "extend-exclude", "extend-include", "fix",
    "force-exclude", "format", "include", "indent-width", "line-length", "lint", "namespace-packages",
    "output-format", "per-file-target-version", "preview", "required-version", "respect-gitignore",
    "show-fixes", "src", "target-version", "unsafe-fixes",
})


class Kind(StrEnum):
    """How the guard reads a watched file."""

    TOML = "toml"
    JSON = "json"
    INI = "ini"
    PRE_COMMIT = "pre-commit"
    SETTINGS = "settings"
    CI = "ci"
    PLUGIN = "plugin"


NAME_KINDS = {
    "pyproject.toml": Kind.TOML,
    "ruff.toml": Kind.TOML,
    ".ruff.toml": Kind.TOML,
    "complexipy.toml": Kind.TOML,
    ".complexipy.toml": Kind.TOML,
    "pyrefly.toml": Kind.TOML,
    "pyrightconfig.json": Kind.JSON,
    "setup.cfg": Kind.INI,
    "tox.ini": Kind.INI,
    ".coveragerc": Kind.INI,
    "mypy.ini": Kind.INI,
    ".mypy.ini": Kind.INI,
    ".flake8": Kind.INI,
    ".importlinter": Kind.INI,
    "pytest.ini": Kind.INI,
    ".pre-commit-config.yaml": Kind.PRE_COMMIT,
    ".pre-commit-config.yml": Kind.PRE_COMMIT,
    ".gitlab-ci.yml": Kind.CI,
    "azure-pipelines.yml": Kind.CI,
    "bitbucket-pipelines.yml": Kind.CI,
    "cloudbuild.yaml": Kind.CI,
    "cloudbuild.yml": Kind.CI,
    "Jenkinsfile": Kind.CI,
}
FILE_PREFIXES = {
    "ruff.toml": "tool.ruff",
    ".ruff.toml": "tool.ruff",
    "complexipy.toml": "tool.complexipy",
    ".complexipy.toml": "tool.complexipy",
    "pyrefly.toml": "tool.pyrefly",
    "pyrightconfig.json": "tool.pyright",
}
WORKFLOW_FOLDERS = frozenset({(".github", "workflows"), (".circleci", "")})
SETTINGS_NAMES = frozenset({"settings.json", "settings.local.json"})
MAX_DEPTH = 64
INI_SECTIONS = (
    (re.compile(r"^coverage:(?P<rest>.+)$"), "tool.coverage.{rest}"),
    (re.compile(r"^mypy$"), "tool.mypy"),
    (re.compile(r"^mypy-(?P<rest>.+)$"), "tool.mypy.overrides.{rest}"),
    (re.compile(r"^importlinter$"), "tool.importlinter"),
    (re.compile(r"^importlinter:contract:(?P<rest>.+)$"), "tool.importlinter.contracts.{rest}"),
    (re.compile(r"^(tool:)?pytest$"), "tool.pytest.ini_options"),
    (re.compile(r"^flake8$"), "tool.flake8"),
    (re.compile(r"^(?P<rest>.+)$"), "ini.{rest}"),
)
ROW_SECTIONS = ("tool.importlinter.contracts.", "tool.mypy.overrides.")


def kind(path: Path) -> Kind | None:
    """How to read the file, or None when the guard does not watch it."""
    if _inside_plugin(path) and not _developing(path):
        return Kind.PLUGIN
    if _is_workflow(path):
        return Kind.CI
    if path.name in SETTINGS_NAMES and path.parent.name == ".claude":
        return Kind.SETTINGS
    return NAME_KINDS.get(path.name)


def _inside_plugin(path: Path) -> bool:
    roots = {PLUGIN_ROOT, *(Path(value).resolve() for value in [environment.get("CLAUDE_PLUGIN_ROOT")] if value)}
    resolved = path.resolve()
    return any(resolved.is_relative_to(root) for root in roots)


def _developing(path: Path) -> bool:
    """Whether the plugin file is the session project's own source: inside the project, in its git work tree, and not an installed copy."""
    project = environment.get("CLAUDE_PROJECT_DIR")
    if not project:
        return False
    root = Path(project).resolve()
    resolved = path.resolve()
    tree = _work_tree(resolved)
    inside = resolved.is_relative_to(root) and not resolved.is_relative_to(_installed_plugins())
    return tree is not None and inside and tree == _work_tree(root)


def _installed_plugins() -> Path:
    configured = environment.get("CLAUDE_CONFIG_DIR")
    folder = Path(configured) if configured else Path.home() / ".claude"
    return (folder / "plugins").resolve()


def _work_tree(start: Path) -> Path | None:
    return next((folder for folder in (start, *start.parents) if (folder / ".git").exists()), None)


def _is_workflow(path: Path) -> bool:
    if path.suffix not in {".yml", ".yaml"}:
        return False
    parent = path.parent
    return (parent.parent.name, parent.name) in WORKFLOW_FOLDERS or (parent.name, "") in WORKFLOW_FOLDERS


def settings(watched: Kind, path: Path, text: str) -> dict[str, object] | None:
    """The file's settings as flat dotted keys, or None when the text does not parse."""
    if not text.strip():
        return {}
    flat: dict[str, object] = {}
    try:
        loaded = READERS[watched](path, text)
        if _deeper_than(loaded, MAX_DEPTH):
            return None
        _flatten(loaded, FILE_PREFIXES.get(path.name, ""), flat)
    except (ValueError, configparser.Error, ImportError, AttributeError, RecursionError):
        return None
    return {_normalize_ruff(key): value for key, value in flat.items()}


def _deeper_than(value: object, limit: int) -> bool:
    """Whether the parsed value nests lists or tables more than `limit` levels, measured without recursion."""
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        children = _children(item)
        if children and depth > limit:
            return True
        stack.extend((child, depth + 1) for child in children)
    return False


def _children(item: object) -> list[object]:
    """The values a parsed list or table holds; none for a scalar."""
    if isinstance(item, dict):
        return list(item.values())
    return list(item) if isinstance(item, list) else []


def _read_toml(_path: Path, text: str) -> dict:
    return tomllib.loads(text)


def _read_json(path: Path, text: str) -> dict:
    loaded = json.loads(text)
    return {"settings": loaded} if path.name in SETTINGS_NAMES else loaded


_ini_parser = functools.partial(configparser.ConfigParser, interpolation=None, strict=False)


def _read_ini(path: Path, text: str) -> dict:
    parser = _ini_parser()
    parser.optionxform = str
    parser.read_string(text)
    tree: dict[str, object] = {}
    for section in parser.sections():
        prefix = _ini_prefix(f"coverage:{section}" if path.name == ".coveragerc" else section)
        if prefix.startswith(ROW_SECTIONS):
            tree[f"{prefix}.{PRESENCE}"] = True
        tree.update({f"{prefix}.{option}": value for option, value in parser.items(section)})
    return tree


def _ini_prefix(section: str) -> str:
    for pattern, template in INI_SECTIONS:
        matched = pattern.match(section)
        if matched:
            return template.format(**matched.groupdict())
    return section


def _read_pre_commit(_path: Path, text: str) -> dict:
    import yaml

    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(str(error)) from error
    if loaded is not None and not isinstance(loaded, dict):
        raise ValueError(type(loaded).__name__)
    return {"precommit": loaded or {}}


READERS = {
    Kind.TOML: _read_toml,
    Kind.JSON: _read_json,
    Kind.SETTINGS: _read_json,
    Kind.INI: _read_ini,
    Kind.PRE_COMMIT: _read_pre_commit,
}


def _flatten(value: object, key: str, flat: dict[str, object]) -> None:
    if isinstance(value, dict):
        _flatten_table(value, key, flat)
    elif isinstance(value, list) and value and all(isinstance(row, dict) for row in value):
        _flatten_rows(value, key, flat)
    else:
        flat[key] = value


def _flatten_table(table: dict, key: str, flat: dict[str, object]) -> None:
    for name, child in table.items():
        _flatten(child, f"{key}.{name}" if key else str(name), flat)


def _flatten_rows(rows: list[dict], key: str, flat: dict[str, object]) -> None:
    for name, row in _named_rows(rows):
        flat[f"{key}.{name}.{PRESENCE}"] = True
        _flatten_table(row, f"{key}.{name}", flat)


def _named_rows(rows: list[dict]) -> list[tuple[str, dict]]:
    seen: Counter[str] = Counter()
    named: list[tuple[str, dict]] = []
    for index, row in enumerate(rows):
        base = _identity(row) or str(index)
        seen[base] += 1
        named.append((base if seen[base] == 1 else f"{base}#{seen[base]}", row))
    return named


def _identity(row: dict) -> str:
    value = next((row[field] for field in IDENTITY_FIELDS if row.get(field)), "")
    return ",".join(map(str, value)) if isinstance(value, list) else str(value)


def _normalize_ruff(key: str) -> str:
    if not key.startswith("tool.ruff."):
        return key
    rest = key.removeprefix("tool.ruff.")
    return key if rest.partition(".")[0] in RUFF_TOP_LEVEL else f"tool.ruff.lint.{rest}"
