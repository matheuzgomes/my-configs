import os
import threading
from contextlib import nullcontext
from pathlib import Path

import pytest

from quality_gates import environment


@pytest.mark.parametrize(
    ("value", "default", "expected"),
    [
        pytest.param("from-process", None, "from-process", id="test_get_reads_the_process_environment_when_no_block_is_active"),
        pytest.param(None, "fallback", "fallback", id="test_environment_get_returns_the_given_default_for_an_unset_variable"),
        pytest.param("value", "fallback", "value", id="test_environment_get_returns_the_set_value_over_the_default"),
    ],
)
def test_get_reads_the_process_environment_or_the_default(monkeypatch: pytest.MonkeyPatch, value: str | None, default: str | None, expected: str):
    monkeypatch.delenv("QG_ENV_X", raising=False)
    if value is not None:
        monkeypatch.setenv("QG_ENV_X", value)
    assert environment.get("QG_ENV_X", default) == expected


def test_inside_a_block_get_reads_only_the_block_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QG_ENV_X", "from-process")
    with environment.use({"QG_ENV_X": "a"}, "/w"):
        assert environment.get("QG_ENV_X") == "a"
        assert environment.get("PATH") is None


def test_a_snapshot_without_a_block_is_a_copy_of_the_process_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QG_ENV_X", "from-process")
    taken = environment.snapshot()
    taken["QG_ENV_X"] = "changed"
    assert environment.snapshot()["QG_ENV_X"] == "from-process"
    assert os.environ["QG_ENV_X"] == "from-process"


def test_a_snapshot_taken_in_a_block_is_a_copy_of_its_environment():
    with environment.use({"X": "a"}, "/w"):
        taken = environment.snapshot()
        taken["X"] = "changed"
        assert environment.snapshot() == {"X": "a"}


def test_nested_blocks_restore_the_outer_values_when_the_inner_exits():
    with environment.use({"X": "outer"}, "/o"):
        with environment.use({"X": "inner"}, "/i"):
            assert environment.get("X") == "inner"
        assert environment.get("X") == "outer"
        assert environment.cwd({}) == Path("/o")


@pytest.mark.parametrize(("payload", "block", "expected"), [
    ({"cwd": "/p"}, "/w", "/p"),
    ({}, "/w", "/w"),
    ({"cwd": ""}, None, os.getcwd()),
])
def test_cwd_is_the_payload_then_the_block_then_the_process(payload: dict[str, object], block: str | None, expected: str):
    with environment.use({}, block) if block is not None else nullcontext():
        assert environment.cwd(payload) == Path(expected)


def test_each_thread_sees_only_the_environment_of_its_own_block():
    barrier = threading.Barrier(2, timeout=5)
    seen: dict[str, str | None] = {}

    def answer(name: str, value: str) -> None:
        with environment.use({"X": value}, "/w"):
            barrier.wait()
            seen[name] = environment.get("X")

    workers = [threading.Thread(target=answer, args=(name, value)) for name, value in (("a", "1"), ("b", "2"))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert seen == {"a": "1", "b": "2"}
