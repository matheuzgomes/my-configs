from pathlib import Path

import pytest

from quality_gates import dryer_pairs

Batch = list[tuple[Path, str]]
Call = tuple[int, list[Batch]]


def sources(root: Path, count: int) -> list[dryer_pairs.Source]:
    found: list[dryer_pairs.Source] = []
    for number in range(count):
        name = f"f{number}.py"
        (root / name).write_text(f"value = {number}\n", encoding="utf-8")
        found.append(dryer_pairs.Source(root / name, name, f"d{number}"))
    return found


def jobs(root: Path, first: int, last: int) -> Batch:
    return [(root / f"f{number}.py", f"d{number}") for number in range(first, last)]


def store_all(root: Path, count: int, cores: int | None) -> None:
    run = dryer_pairs.Run(
        root=root,
        spans=[],
        threshold=0.8,
        min_lines=6,
        store=dryer_pairs.Store(root / "cache"),
        cores=cores,
    )
    dryer_pairs._store_all(run, sources(root, count))


@pytest.fixture
def pooled(monkeypatch: pytest.MonkeyPatch) -> list[Call]:
    calls: list[Call] = []

    def fake_pooled(batches: list[Batch], count: int, *_rest: object) -> list[dict[str, bytes]]:
        calls.append((count, batches))
        return [{} for _ in batches]

    monkeypatch.setattr(dryer_pairs, "_pooled", fake_pooled)
    return calls


def test_pool_size_follows_the_run_cores(tmp_path: Path, pooled: list[Call]) -> None:
    store_all(tmp_path, 3000, 22)
    assert [count for count, _ in pooled] == [8]


def test_pool_batches_split_jobs_into_equal_slices(tmp_path: Path, pooled: list[Call]) -> None:
    store_all(tmp_path, 3000, 22)
    assert pooled[0][1] == [jobs(tmp_path, number * 375, (number + 1) * 375) for number in range(8)]


def test_each_job_gets_its_own_batch_when_workers_outnumber_jobs(
    tmp_path: Path, pooled: list[Call], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dryer_pairs, "workers", lambda missing, cores: 3)
    store_all(tmp_path, 3, None)
    assert pooled == [(3, [jobs(tmp_path, 0, 1), jobs(tmp_path, 1, 2), jobs(tmp_path, 2, 3)])]


@pytest.mark.parametrize(
    ("total", "cores", "expected"),
    [(3, None, False), (300, 3, True), (3000, 22, True)],
)
def test_pool_runs_only_with_more_than_one_worker(
    tmp_path: Path, pooled: list[Call], total: int, cores: int | None, *, expected: bool
) -> None:
    store_all(tmp_path, total, cores)
    assert bool(pooled) is expected
