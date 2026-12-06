"""In-process memo of the complexipy and dryer analyzers, so one pytest run pays for each distinct input once."""

import copy
import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from quality_gates import tools

BYPASS: frozenset[str] = frozenset({"tools.py", "dryer_pairs.py", "environment.py"})
MEMO: dict[tuple[object, ...], object] = {}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mutated_module(mutant: str) -> str | None:
    """The file name of the quality_gates module a mutmut mutant name belongs to, or None when the name is not a mutant's."""
    package, _, rest = mutant.partition(".")
    module = rest.partition(".")[0]
    return f"{module}.py" if package == "quality_gates" and module else None


def complexity_key(texts: dict[str, str]) -> tuple[object, ...]:
    """The complete input of a complexity call as a hashable key."""
    return tuple(sorted(texts.items()))


def dryer_key(tree: Path, spans: list[list], threshold: float, min_lines: int) -> tuple[object, ...]:
    """The complete input of a dryer call: every Python file's relative path and bytes, the spans, the thresholds and the dryer script."""
    root = tree.resolve()
    files = tuple(sorted((path.relative_to(root).as_posix(), _digest(path)) for path in root.rglob("*.py")))
    script = Path(tools.__file__).with_name("dryer_pairs.py")
    return (files, json.dumps(spans), threshold, min_lines, _digest(script))


def _remember[T](store: dict[tuple[object, ...], object], key: tuple[object, ...], timeout: float, run: Callable[[], T]) -> T:
    if tools.limit(timeout) is not None and key in store:
        return cast(T, copy.deepcopy(store[key]))
    result = run()
    if result is not None:
        store[key] = copy.deepcopy(result)
    return result


def install(monkeypatch: pytest.MonkeyPatch, memo: dict[tuple[object, ...], object], *, mutant: str | None = None) -> None:
    """Replace the complexity and dryer analyzers with memoized wrappers, unless the active mutant (MUTANT_UNDER_TEST by default) changes one of them."""
    active = os.environ.get("MUTANT_UNDER_TEST", "") if mutant is None else mutant
    if mutated_module(active) in BYPASS:
        return
    run_complexity = tools.complexity
    run_dryer = tools.dryer

    def complexity(texts: dict[str, str]) -> dict[str, dict[int, int]] | None:
        key: tuple[object, ...] = ("complexity", complexity_key(texts))
        return _remember(memo, key, tools.TIMEOUT, lambda: run_complexity(texts))

    def dryer(tree: Path, spans: list[list], threshold: float, min_lines: int, cache: Path) -> str | None:
        key: tuple[object, ...] = ("dryer", dryer_key(tree, spans, threshold, min_lines))
        return _remember(memo, key, tools.DRYER_TIMEOUT, lambda: run_dryer(tree, spans, threshold, min_lines, cache))

    monkeypatch.setattr(tools, "complexity", complexity)
    monkeypatch.setattr(tools, "dryer", dryer)
