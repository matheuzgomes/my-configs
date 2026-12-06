"""Layer direction: an inner layer of the architecture must not import a layer further out."""

import ast
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from quality_gates import repo, source
from quality_gates.violation import Violation

RULE = "layer-import"
MESSAGE = "{module} is in the outer layer {outer}, and {inner} code must not import it: depend on an interface the {inner} layer owns"
DEFAULT_SOURCE = "src"

type Item = tuple[int, str, str]


@dataclass(frozen=True, slots=True)
class Declaration:
    """The layers of a repository, innermost first, and the folder that holds their packages."""

    layers: tuple[str, ...]
    source: str


def layers(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Imports the session added that point from the file's layer to a layer further out."""
    root = repo.root(path)
    declaration = _declaration(root)
    if declaration is None:
        return []
    inner = _layer_index(path.relative_to(root).parts, declaration)
    if inner is None:
        return []
    found = []
    for line, module in _fresh(_imports(source.parse(after)), _imports(source.parse(before)), changed):
        outer = _outer_index(module, inner, declaration)
        if outer is not None:
            message = MESSAGE.format(module=module, outer=declaration.layers[outer], inner=declaration.layers[inner])
            found.append(Violation(str(path), line, RULE, message, module))
    return found


def _declaration(root: Path) -> Declaration | None:
    pyproject = repo.read_toml(root / "pyproject.toml")
    own = pyproject.get("tool", {}).get("quality-gates")
    if isinstance(own, dict) and isinstance(own.get("layers"), list):
        return Declaration(tuple(own["layers"]), own.get("source", DEFAULT_SOURCE))
    return _importlinter(pyproject)


def _importlinter(pyproject: dict) -> Declaration | None:
    contracts = pyproject.get("tool", {}).get("importlinter", {}).get("contracts", [])
    for contract in contracts:
        if isinstance(contract, dict) and contract.get("type") == "layers":
            return Declaration(tuple(reversed(contract.get("layers", []))), DEFAULT_SOURCE)
    return None


def _layer_index(parts: tuple[str, ...], declaration: Declaration) -> int | None:
    if len(parts) > 1 and parts[0] == declaration.source and parts[1] in declaration.layers:
        return declaration.layers.index(parts[1])
    return None


def _outer_index(module: str, inner: int, declaration: Declaration) -> int | None:
    parts = module.split(".")
    if parts[0] == declaration.source:
        parts = parts[1:]
    if not parts or parts[0] not in declaration.layers:
        return None
    outer = declaration.layers.index(parts[0])
    return outer if outer > inner else None


def _imports(tree: ast.Module | None) -> list[Item]:
    if tree is None:
        return []
    return [
        (node.lineno, ast.unparse(node), module)
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for module in _modules(node)
    ]


def _modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level or node.module is None:
        return []
    return [node.module]


def _fresh(current: list[Item], previous: list[Item], changed: frozenset[int]) -> list[tuple[int, str]]:
    pool = Counter(text for _, text, _ in previous)
    pool.subtract(text for line, text, _ in current if line not in changed)
    fresh = []
    for line, text, module in current:
        if line not in changed:
            continue
        if pool[text] > 0:
            pool[text] -= 1
            continue
        fresh.append((line, module))
    return fresh
