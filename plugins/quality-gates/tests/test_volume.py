"""Benchmark: a session on a 3,000-file repository must stay under 3 s and 60 MB per hook process.

Run with `pytest -m volume -s`. The default run deselects it (tests/conftest.py).
"""

import json
import resource
import statistics
import subprocess
import time
from pathlib import Path

import pytest
from test_client import PLUGIN, SLOW, SOURCE, run_client, running
from test_hooks import edit, stop

from quality_gates import client_build, duplicates

FILES = 3_000
FILES_PER_FOLDER = 100
FUNCTIONS = 6
NEAR_DUPLICATE_EVERY = 100
EDITED = (10, 20, 30, 40, 50)
MAX_SECONDS = 3.0
MAX_PEAK_KB = 60 * 1024
MAX_WARM_SECONDS = 1.0
WARM_EVENTS = 100
MORE_EVENTS = 1000
MAX_MEDIAN_SECONDS = 0.007
MAX_GROWTH_KB = 10 * 1024
PRE_BASH = json.dumps({"tool_input": {"command": "ls"}})
GIT = ["-c", "user.name=bench", "-c", "user.email=bench@example.com"]


def function(seed: int, number: int) -> str:
    return f'''
def compute_{seed}_{number}(values: list[int], scale: int = 1) -> int:
    """Scale the non-negative values and add them up."""
    total = 0
    for value in values:
        if value < 0:
            continue
        total += value * scale
    return total

'''


def module_text(index: int) -> str:
    source = index - 1 if index % NEAR_DUPLICATE_EVERY == 1 else index
    text = "".join(function(source, number) for number in range(FUNCTIONS))
    return text if source == index else text.replace("scale: int = 1", "scale: int = 2")


def edit_inside_a_function(text: str) -> str:
    return text.replace("if value < 0:", "if value <= 0:", 1)


def messages(answers: list[dict | None]) -> list[str]:
    return [(answer or {}).get("systemMessage", "") for answer in answers]


def path_of(root: Path, index: int) -> Path:
    return root / f"pkg_{index // FILES_PER_FOLDER:02d}" / f"mod_{index:04d}.py"


def build_repository(root: Path) -> None:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for index in range(FILES):
        path = path_of(root, index)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(module_text(index), encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(root), *GIT, "commit", "-qm", "base"], check=True)


@pytest.mark.volume
def test_a_session_on_three_thousand_files_stays_within_time_and_memory(tmp_path: Path):
    root = tmp_path / "big"
    build_repository(root)
    started = time.perf_counter()
    answers = []
    for index in EDITED:
        path = path_of(root, index)
        before = path.read_text(encoding="utf-8")
        answers.append(edit(path, before, edit_inside_a_function(before)))
    answers.append(stop())
    elapsed = time.perf_counter() - started
    peak_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    print(f"volume: {elapsed:.2f} s wall, {peak_kb / 1024:.1f} MB peak child RSS")
    assert not [message for message in messages(answers) if "could not run" in message]
    assert elapsed < MAX_SECONDS, f"session took {elapsed:.2f} s, limit {MAX_SECONDS} s"
    assert peak_kb < MAX_PEAK_KB, f"peak child RSS {peak_kb / 1024:.1f} MB, limit {MAX_PEAK_KB // 1024} MB"


@pytest.mark.volume
def test_a_second_stop_on_the_same_repository_spends_under_a_second_in_dryer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "data"))
    root = tmp_path / "big"
    build_repository(root)
    path = path_of(root, EDITED[0])
    before = path.read_text(encoding="utf-8")
    edited = edit_inside_a_function(before)
    path.write_text(edited, encoding="utf-8")
    line = next(number for number, text in enumerate(edited.splitlines(), start=1) if "if value <= 0:" in text)
    changed = {path: frozenset({line})}
    cold = duplicates.duplicates(changed)
    started = time.perf_counter()
    warm = duplicates.duplicates(changed)
    elapsed = time.perf_counter() - started
    print(f"volume: second stop spent {elapsed:.2f} s in dryer")
    assert warm == cold
    assert elapsed <= MAX_WARM_SECONDS, f"second stop took {elapsed:.2f} s, limit {MAX_WARM_SECONDS} s"


def timed_event(client: Path, socket_path: Path) -> float:
    started = time.perf_counter()
    done = run_client(client, socket_path, SLOW, "pre-bash", PRE_BASH)
    elapsed = time.perf_counter() - started
    assert done.stdout != b"SLOW"
    return elapsed


@pytest.mark.volume
def test_the_client_serves_pre_bash_events_fast_without_memory_growth(tmp_path: Path) -> None:
    client = client_build.ensure_client(tmp_path / "bin", SOURCE)
    assert client is not None
    with running(PLUGIN, tmp_path / "data") as socket_path:
        times = [timed_event(client, socket_path) for _ in range(WARM_EVENTS)]
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        for _ in range(MORE_EVENTS):
            timed_event(client, socket_path)
        after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    median = statistics.median(times)
    growth = after - before
    print(f"volume: median {median * 1000:.2f} ms per pre-bash event, ru_maxrss grew {growth} KB over {MORE_EVENTS} events")
    assert median <= MAX_MEDIAN_SECONDS
    assert growth <= MAX_GROWTH_KB
