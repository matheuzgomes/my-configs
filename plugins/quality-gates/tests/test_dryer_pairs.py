import io
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any

import pytest

from quality_gates import dryer_pairs, tools

SPANNED = re.compile(r"DUPLICATE score=([0-9.]+)\n\s+(\S+):(\d+)-(\d+)\n\s+(\S+):(\d+)-(\d+)")
TOTAL = """def total(start, step):
    values = []
    for offset in range(start, step):
        values.append(offset * step + start)
    values.sort()
    return sum(values) + len(values)
"""
TOTAL_COPY = """def summed(first, gap):
    values = []
    for position in range(first, gap):
        values.append(position * gap + first)
    values.sort()
    return sum(values) + len(values)
"""
SHORT = """def short(start, step):
    values = []
    for offset in range(start, step):
        values.append(offset)
    values.sort()
    return values
"""
LONG = """def long(start, step):
    values = []
    for offset in range(start, step):
        values.append(offset * step + start)
    values.sort()
    total = sum(values) + len(values)
    doubled = [value * 2 for value in values]
    shifted = [value + step for value in doubled]
    pairs = list(zip(values, shifted))
    ratio = total / (len(pairs) + 1)
    rounded = round(ratio, 3)
    labels = [f"{left}-{right}" for left, right in pairs]
    joined = ",".join(labels)
    return joined, rounded, total
"""
SPANS = [["src/a.py", 1, 6]]
POOL_FILES: dict[str, str] = {f"src/m{index:03}.py": TOTAL + f"\nINDEX = {index}\n" for index in range(600)}


class BrokenPool:
    def __init__(self, max_workers: int) -> None:
        self.max_workers = max_workers

    def __enter__(self) -> "BrokenPool":
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False

    def map(self, function: Callable[..., Any], *iterables: Iterable[Any]) -> Iterator[Any]:
        first: tuple[Any, ...] = next(zip(*iterables, strict=True))
        yield function(*first)
        raise BrokenProcessPool("worker died")


def record_pid(batch: list[tuple[Path, str]], root: Path, min_lines: int, folder: Path) -> dict[str, bytes]:
    time.sleep(0.2)
    (folder / str(os.getpid())).touch()
    return {}


def refuse(*args: object, **kwargs: object) -> None:
    raise PermissionError("utime refused")


def build(tree: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text, encoding="utf-8")


def entries(cache: Path) -> dict[str, int]:
    return {path.name: path.stat().st_ino for path in cache.rglob("*") if path.is_file()}


def pairs(report: str) -> set[frozenset[str]]:
    return {frozenset((first, second)) for _, first, _, _, second, _, _ in SPANNED.findall(report)}


def in_process(tree: Path, spans: list[list], min_lines: int, cache: Path) -> str:
    return dryer_pairs.report(tools.dryer_request(tree, spans, 0.8, min_lines, cache))


def test_second_run_reports_the_same_pairs_and_keeps_every_entry(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    cache = tmp_path / "cache"
    first = in_process(tree, SPANS, 6, cache)
    before = entries(cache)
    second = in_process(tree, SPANS, 6, cache)
    assert "src/b.py" in first
    assert second == first
    assert entries(cache) == before


def test_edited_file_adds_one_entry_and_keeps_the_others(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY, "src/c.py": SHORT})
    cache = tmp_path / "cache"
    in_process(tree, SPANS, 6, cache)
    before = entries(cache)
    build(tree, {"src/c.py": SHORT + "\nEXTRA = 1\n"})
    in_process(tree, SPANS, 6, cache)
    after = entries(cache)
    assert len(set(after) - set(before)) == 1
    assert all(after[name] == before[name] for name in before)


def test_garbage_entry_is_rebuilt_and_the_report_is_unchanged(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    cache = tmp_path / "cache"
    first = in_process(tree, SPANS, 6, cache)
    for path in cache.rglob("*"):
        if path.is_file():
            path.write_bytes(b"garbage")
    second = in_process(tree, SPANS, 6, cache)
    assert second == first
    assert all(path.read_bytes().startswith(b"QGD1") for path in cache.rglob("*") if path.is_file())


def test_cache_under_a_regular_file_gives_the_same_report(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    expected = in_process(tree, SPANS, 6, tmp_path / "writable")
    blocker = tmp_path / "blocker"
    blocker.write_text("not a folder", encoding="utf-8")
    report = in_process(tree, SPANS, 6, blocker / "cache")
    assert "src/b.py" in expected
    assert report == expected


def test_size_mismatch_is_not_paired_while_near_copies_are(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY, "src/short.py": SHORT, "src/long.py": LONG})
    spans = [["src/a.py", 1, 6], ["src/short.py", 1, 6], ["src/long.py", 1, 14]]
    found = pairs(in_process(tree, spans, 6, tmp_path / "cache"))
    assert frozenset(("src/a.py", "src/b.py")) in found
    assert frozenset(("src/short.py", "src/long.py")) not in found


def test_each_min_lines_uses_its_own_key_folder(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    cache = tmp_path / "cache"
    in_process(tree, SPANS, 6, cache)
    in_process(tree, SPANS, 7, cache)
    folders = {path.parent for path in cache.rglob("*") if path.is_file()}
    assert len(folders) == 2


@pytest.mark.parametrize(
    ("missing", "cores", "expected"),
    [
        (20, 22, 1),
        (3000, 22, 8),
        (3000, 2, 1),
        (3000, 1, 1),
        (3000, None, 1),
        (3000, 4, 3),
        (300, 22, 2),
        (3000, 9, 8),
    ],
    ids=[
        "test_workers_scale_with_missing_files_and_cores",
        "test_workers_scale_with_missing_files_and_cores",
        "test_workers_scale_with_missing_files_and_cores",
        "test_workers_scale_with_missing_files_and_cores",
        "test_workers_scale_with_missing_files_and_cores",
        "test_workers_leave_one_core_free",
        "test_workers_leave_one_core_free",
        "test_workers_leave_one_core_free",
    ],
)
def test_workers_scale_with_missing_files_and_cores(missing: int, cores: int | None, expected: int) -> None:
    assert dryer_pairs.workers(missing, cores) == expected


def test_pool_path_reports_the_same_pairs_as_a_warm_cache(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, POOL_FILES)
    spans = [["src/m000.py", 1, 6]]
    cache = tmp_path / "cache"
    cold = in_process(tree, spans, 6, cache)
    warm = in_process(tree, spans, 6, cache)
    assert "src/m599.py" in cold
    assert warm == cold


def test_unwritable_cache_in_the_pool_gives_the_writable_report(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, POOL_FILES)
    spans = [["src/m000.py", 1, 6]]
    expected = in_process(tree, spans, 6, tmp_path / "writable")
    blocker = tmp_path / "blocker"
    blocker.write_text("not a folder", encoding="utf-8")
    first = in_process(tree, spans, 6, blocker / "cache")
    second = in_process(tree, spans, 6, blocker / "cache")
    assert "src/m599.py" in expected
    assert first == expected
    assert second == expected


def test_store_step_writes_one_valid_entry_per_distinct_content_in_workers(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, POOL_FILES)
    cache = tmp_path / "cache"
    root = tree.resolve()
    run = dryer_pairs.Run(
        root=root,
        spans=[],
        threshold=0.8,
        min_lines=6,
        store=dryer_pairs.Store(dryer_pairs._folder(cache, dryer_pairs.key("pin", 6))),
        cores=os.process_cpu_count(),
    )
    dryer_pairs._store_all(run, dryer_pairs._sources(root))
    assert run.store.unsaved == {}
    stored = [path for path in cache.rglob("*") if path.is_file()]
    assert len(stored) == len(set(POOL_FILES.values()))
    assert all(path.read_bytes().startswith(b"QGD1") for path in stored)


def test_the_pool_returns_what_each_batch_stores_in_process(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    root = tree.resolve()
    absent = tmp_path / "absent"
    batches = [[(source.path, source.digest)] for source in dryer_pairs._sources(root)]
    alone = [dryer_pairs._store_batch(batch, root, 6, absent) for batch in batches]
    assert [len(unsaved) for unsaved in alone] == [1, 1]
    assert dryer_pairs._pooled(batches, 2, root, 6, absent) == alone


def test_a_pool_of_one_worker_runs_every_batch_in_one_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dryer_pairs, "_store_batch", record_pid)
    batches: list[list[tuple[Path, str]]] = [[] for _ in range(4)]
    folder = tmp_path / "pids"
    folder.mkdir()
    dryer_pairs._pooled(batches, 1, tmp_path, 6, folder)
    assert len(list(folder.iterdir())) == 1


def test_broken_pool_leaves_every_missing_file_stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree = tmp_path / "tree"
    build(tree, POOL_FILES)
    cache = tmp_path / "cache"
    monkeypatch.setattr(dryer_pairs, "ProcessPoolExecutor", BrokenPool)
    in_process(tree, [["src/m000.py", 1, 6]], 6, cache)
    stored = [path for path in cache.rglob("*") if path.is_file()]
    assert len(stored) == len(set(POOL_FILES.values()))
    assert all(path.read_bytes().startswith(b"QGD1") for path in stored)


def test_entry_is_read_when_its_mtime_cannot_be_refreshed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    payload = b"QGD1\x00"
    (folder / "digest").write_bytes(payload)
    monkeypatch.setattr(dryer_pairs.os, "utime", refuse)
    assert dryer_pairs.Store(folder).read("digest") == payload


def test_report_in_process_matches_the_uvx_launch(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    launched = tools.dryer(tree, SPANS, 0.8, 6, tmp_path / "uvx-cache")
    assert launched is not None
    assert "src/b.py" in launched
    assert dryer_pairs.report(tools.dryer_request(tree, SPANS, 0.8, 6, tmp_path / "cache")) == launched


def test_main_writes_the_report_of_the_request_on_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    request = tools.dryer_request(tree, SPANS, 0.8, 6, tmp_path / "cache")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
    dryer_pairs.main()
    assert capsys.readouterr().out == dryer_pairs.report(request)
