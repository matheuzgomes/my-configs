import copy
import importlib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from quality_gates import tools
from tests import memo as memo_module

RESULT: dict[str, dict[int, int]] = {"a.py": {1: 2}}
TEXTS: dict[str, str] = {"a.py": "x = 1\n"}
SPANS: list[list] = [[1, 2]]
REPORT: str = "pairs"
STOP_MODULES: tuple[str, ...] = ("test_coverage_stop", "test_valve", "test_own_run_stop", "test_review_gate", "test_hooks")


def _counting_complexity(monkeypatch: pytest.MonkeyPatch, result: dict[str, dict[int, int]] | None) -> list[dict[str, str]]:
    calls: list[dict[str, str]] = []

    def fake(texts: dict[str, str]) -> dict[str, dict[int, int]] | None:
        calls.append(dict(texts))
        return copy.deepcopy(result)

    monkeypatch.setattr(tools, "complexity", fake)
    return calls


def _counting_dryer(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, list[list], float, int, Path]]:
    calls: list[tuple[Path, list[list], float, int, Path]] = []

    def fake(tree: Path, spans: list[list], threshold: float, min_lines: int, cache: Path) -> str | None:
        calls.append((tree, spans, threshold, min_lines, cache))
        return REPORT

    monkeypatch.setattr(tools, "dryer", fake)
    return calls


def _tree(root: Path, text: str) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "m.py").write_text(text, encoding="utf-8")
    return root


def test_repeated_complexity_call_runs_the_analyzer_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _counting_complexity(monkeypatch, RESULT)
    memo_module.install(monkeypatch, {}, mutant="")
    first = tools.complexity(TEXTS)
    second = tools.complexity(TEXTS)
    assert len(calls) == 1
    assert first == second == RESULT


@pytest.mark.parametrize(
    "texts",
    [
        pytest.param({"b.py": "x = 1\n"}, id="file-name"),
        pytest.param({"a.py": "x = 2\n"}, id="content"),
    ],
)
def test_complexity_call_with_other_input_runs_the_analyzer_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, texts: dict[str, str]
) -> None:
    calls = _counting_complexity(monkeypatch, RESULT)
    memo_module.install(monkeypatch, {}, mutant="")
    tools.complexity(TEXTS)
    tools.complexity(texts)
    assert len(calls) == 2


def test_dryer_call_over_identical_trees_runs_the_analyzer_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _counting_dryer(monkeypatch)
    memo_module.install(monkeypatch, {}, mutant="")
    first = tools.dryer(_tree(tmp_path / "a", "x = 1\n"), SPANS, 0.5, 3, tmp_path / "a.json")
    second = tools.dryer(_tree(tmp_path / "b", "x = 1\n"), SPANS, 0.5, 3, tmp_path / "b.json")
    assert len(calls) == 1
    assert first == second == REPORT


@pytest.mark.parametrize(
    "second",
    [
        pytest.param(("x = 2\n", SPANS, 0.5, 3), id="content"),
        pytest.param(("x = 1\n", [[1, 3]], 0.5, 3), id="spans"),
        pytest.param(("x = 1\n", SPANS, 0.6, 3), id="threshold"),
        pytest.param(("x = 1\n", SPANS, 0.5, 4), id="min-lines"),
    ],
)
def test_dryer_call_with_other_input_runs_the_analyzer_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, second: tuple[str, list[list], float, int]
) -> None:
    calls = _counting_dryer(monkeypatch)
    memo_module.install(monkeypatch, {}, mutant="")
    tools.dryer(_tree(tmp_path / "a", "x = 1\n"), SPANS, 0.5, 3, tmp_path / "a.json")
    text, spans, threshold, min_lines = second
    tools.dryer(_tree(tmp_path / "b", text), spans, threshold, min_lines, tmp_path / "b.json")
    assert len(calls) == 2


def test_expired_deadline_bypasses_the_cached_complexity_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _counting_complexity(monkeypatch, RESULT)
    memo_module.install(monkeypatch, {}, mutant="")
    tools.complexity(TEXTS)
    tools.deadline(0)
    tools.complexity(TEXTS)
    assert len(calls) == 2


def test_complexity_none_result_is_not_cached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _counting_complexity(monkeypatch, None)
    memo_module.install(monkeypatch, {}, mutant="")
    tools.complexity(TEXTS)
    tools.complexity(TEXTS)
    assert len(calls) == 2


def test_caller_changes_to_a_returned_complexity_result_do_not_reach_the_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _counting_complexity(monkeypatch, RESULT)
    memo_module.install(monkeypatch, {}, mutant="")
    first = tools.complexity(TEXTS)
    assert first is not None
    first["a.py"][99] = 0
    second = tools.complexity(TEXTS)
    assert second == RESULT


@pytest.mark.parametrize("module", ["tools", "dryer_pairs", "environment"])
def test_a_mutant_of_an_analyzer_module_leaves_the_analyzers_alone(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    before_complexity: Callable[[dict[str, str]], dict[str, dict[int, int]] | None] = tools.complexity
    before_dryer = tools.dryer
    memo_module.install(monkeypatch, {}, mutant=f"quality_gates.{module}.x_run__mutmut_3")
    assert (tools.complexity, tools.dryer) == (before_complexity, before_dryer)


@pytest.mark.parametrize("mutant", ["quality_gates.hooks.x_main__mutmut_1", "", "stats"])
def test_without_an_analyzer_mutant_both_analyzers_are_memoized(monkeypatch: pytest.MonkeyPatch, mutant: str) -> None:
    before_complexity = tools.complexity
    before_dryer = tools.dryer
    memo_module.install(monkeypatch, {}, mutant=mutant)
    assert (tools.complexity is before_complexity, tools.dryer is before_dryer) == (False, False)


@pytest.mark.parametrize(
    ("mutant", "module"),
    [("quality_gates.tools.x_dryer__mutmut_12", "tools.py"), ("quality_gates.state.xǁSessionǁchanged_by__mutmut_2", "state.py"), ("stats", None), ("", None), ("other.tools.x_f__mutmut_1", None)],
)
def test_the_mutated_module_comes_from_the_mutant_name(mutant: str, module: str | None) -> None:
    assert memo_module.mutated_module(mutant) == module


def test_by_default_the_active_mutant_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    before_dryer = tools.dryer
    monkeypatch.setenv("MUTANT_UNDER_TEST", "quality_gates.environment.x_get__mutmut_1")
    memo_module.install(monkeypatch, {})
    assert tools.dryer is before_dryer


@pytest.mark.parametrize("module", STOP_MODULES)
def test_stop_module_applies_the_analyzer_memo_fixture(module: str) -> None:
    loaded: ModuleType = importlib.import_module(module)
    assert loaded.pytestmark.mark.name == "usefixtures" and loaded.pytestmark.mark.args == ("analyzer_memo",)
