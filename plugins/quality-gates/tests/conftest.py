"""Shared fixtures: a throwaway git repository, an isolated home and plugin data folder."""

import contextlib
import importlib.metadata
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from quality_gates import baseline, tools, working_run
from tests import memo
from tests.inprocess import gate_pytest

GRAMMAR_ROOT = "import pathlib, tree_sitter_language_pack as pack; print(pathlib.Path(pack.cache_dir()).parents[2])"


@pytest.fixture(autouse=True)
def working_run_memo() -> Iterator[None]:
    working_run.forget()
    yield
    working_run.forget()


@pytest.fixture(autouse=True)
def tools_state() -> Iterator[None]:
    tools.clear_skipped()
    tools.deadline(None)
    yield
    tools.clear_skipped()
    tools.deadline(None)


@pytest.fixture(autouse=True)
def inprocess_gate_pytest(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("e2e") is None:
        monkeypatch.setattr(baseline, "_run_pytest", gate_pytest)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    original = working_run._run_in
    calls: list[Path] = []

    def counted(python: Path, top: Path, folder: Path, tests: tuple[str, ...]) -> working_run.Run | None:
        calls.append(top)
        return original(python, top, folder, tests)

    monkeypatch.setattr(working_run, "_run_in", counted)
    return calls


@pytest.fixture(autouse=True)
def home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(folder))
    return folder


@pytest.fixture(autouse=True)
def plugin_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "plugin-data"
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(folder))
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "off")
    monkeypatch.setenv("QUALITY_GATES_SERVER", "off")
    monkeypatch.setenv("QUALITY_GATES_ORCHESTRATION", "off")
    monkeypatch.setenv("QUALITY_GATES_SHARED_CHECKOUT", "off")
    return folder


@pytest.fixture
def analyzer_memo(monkeypatch: pytest.MonkeyPatch) -> None:
    memo.install(monkeypatch, memo.MEMO)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


SHARED_CACHES: dict[str, list[str]] = {
    "UV_CACHE_DIR": ["uv", "cache", "dir"],
    "UV_PYTHON_INSTALL_DIR": ["uv", "python", "dir"],
    "TREE_SITTER_LANGUAGE_PACK_CACHE_DIR": ["uvx", "-q", "--from", tools.DRYER, "--with", tools.LANGUAGE_PACK, "python", "-c", GRAMMAR_ROOT],
}


def mutmut_extras() -> tuple[str, ...]:
    """The uvx pin of the installed mutmut, so dryer's copy of the source imports resolve; () when mutmut is absent."""
    try:
        installed = importlib.metadata.version("mutmut")
    except importlib.metadata.PackageNotFoundError:
        return ()
    return ("--with", f"mutmut=={installed}")


@pytest.fixture(autouse=True)
def dryer_with_mutmut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "DRYER_WITH", mutmut_extras())


def share_caches() -> None:
    """Point the download caches at the developer's before tests move HOME; a command that fails leaves its cache per test."""
    for name, command in SHARED_CACHES.items():
        if name in os.environ:
            continue
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            os.environ[name] = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60).stdout.strip()


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "volume: the 3,000-file benchmark, deselected unless -m selects it")
    config.addinivalue_line("markers", "e2e: runs the hook or pytest in a real subprocess, end to end")
    share_caches()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if "volume" in (config.getoption("markexpr") or ""):
        return
    deselected = [item for item in items if "volume" in item.keywords]
    if deselected:
        items[:] = [item for item in items if "volume" not in item.keywords]
        config.hook.pytest_deselected(items=deselected)
