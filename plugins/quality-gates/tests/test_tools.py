import json
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from quality_gates import environment, tools

CLEAN = "def total(values):\n    return sum(values)\n"


@pytest.fixture(autouse=True)
def _forget_prefixes() -> None:
    tools._PREFIXES.clear()


def _write_config(tmp_path: Path) -> Path:
    config = tmp_path / "ruff.toml"
    config.write_text("", encoding="utf-8")
    return config


def test_a_skip_noted_in_another_thread_is_not_seen_here():
    worker = threading.Thread(target=tools.skip, args=("ruff",))
    worker.start()
    worker.join()
    assert tools.skipped() == set()


def test_a_deadline_set_in_another_thread_does_not_cap_this_one():
    worker = threading.Thread(target=tools.deadline, args=(0,))
    worker.start()
    worker.join()
    assert tools.limit(30) == 30


def test_clear_skipped_forgets_every_skip():
    tools.skip("a")
    tools.clear_skipped()
    assert tools.skipped() == set()


def test_dryer_request_names_the_tree_spans_cache_and_pin(tmp_path: Path) -> None:
    request = tools.dryer_request(tmp_path, [["src/a.py", 1, 6]], 0.8, 6, tmp_path / "cache")
    assert request == {
        "root": str(tmp_path.resolve()),
        "threshold": 0.8,
        "min_lines": 6,
        "spans": [["src/a.py", 1, 6]],
        "cache": str(tmp_path / "cache"),
        "pin": tools.DRYER,
    }


def test_dryer_launches_the_script_with_the_extras_between_the_pin_and_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def echo(arguments: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(arguments, 0, stdout=" ".join(arguments), stderr="")

    monkeypatch.setattr(tools, "DRYER_WITH", ("--with", "x==1"))
    monkeypatch.setattr(tools, "_run", echo)
    script = str(Path(tools.__file__).with_name("dryer_pairs.py"))
    assert tools.dryer(tmp_path, [["src/a.py", 1, 6]], 0.8, 6, tmp_path / "cache") == f"--from {tools.DRYER} --with {tools.LANGUAGE_PACK} --with x==1 python -I {script}"


def test_ruff_runs_its_process_with_the_active_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = tmp_path / "ruff.toml"
    config.write_text("", encoding="utf-8")
    captured: dict[str, object] = {}

    def record(*_args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="[]", stderr="")

    monkeypatch.setattr(subprocess, "run", record)
    with environment.use({"K": "v"}, "/w"):
        assert tools.ruff(tmp_path / "m.py", CLEAN, config) == []
    assert captured["env"] == {"K": "v"}


def test_a_spent_deadline_skips_ruff_without_a_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = tmp_path / "ruff.toml"
    config.write_text("", encoding="utf-8")

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a process was started after the deadline")

    monkeypatch.setattr(subprocess, "run", refuse)
    tools.deadline(0)
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) is None
    assert "ruff" in tools.skipped()


def test_the_ruff_prefix_is_looked_up_once_for_two_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = _write_config(tmp_path)
    real_run = subprocess.run
    commands: list[list[str]] = []

    def spy(command: list[str], *args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    first = tools.ruff(tmp_path / "m.py", CLEAN, config)
    assert tools.RUFF in tools._PREFIXES
    second = tools.ruff(tmp_path / "m.py", CLEAN, config)
    lookups = [command for command in commands if command[3:4] == ["python"]]
    assert first == second == []
    assert len(lookups) == 1


def test_a_prefix_without_its_binary_falls_back_to_uvx(tmp_path: Path):
    config = _write_config(tmp_path)
    tools._PREFIXES[tools.RUFF] = tmp_path
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) == []


def test_a_binary_that_cannot_run_falls_back_to_uvx_and_forgets_the_prefix(tmp_path: Path):
    config = _write_config(tmp_path)
    binary = tmp_path / "prefix" / "bin" / "ruff"
    binary.parent.mkdir(parents=True)
    binary.write_text("", encoding="utf-8")
    binary.chmod(0o644)
    tools._PREFIXES[tools.RUFF] = tmp_path / "prefix"
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) == []
    assert tools.RUFF not in tools._PREFIXES


def test_an_unknown_pin_has_no_prefix_and_stores_nothing():
    pin = "no-such-tool-xyz@0.0.1"
    assert tools._prefix(pin) is None
    assert pin not in tools._PREFIXES


def test_dryer_runs_its_python_from_the_prefix():
    command = tools._direct(["--from", tools.DRYER, "python", "-I", "x.py"])
    assert command is not None
    assert command[-2:] == ["-I", "x.py"]
    assert command[0].endswith("/bin/python")


def test_ruff_is_skipped_when_uvx_cannot_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = _write_config(tmp_path)
    monkeypatch.setattr(tools, "_uvx", lambda: str(tmp_path / "no-uvx"))
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) is None
    assert "ruff" in tools.skipped()


def test_ruff_is_skipped_when_its_process_times_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = _write_config(tmp_path)
    binary = tmp_path / "prefix" / "bin" / "ruff"
    binary.parent.mkdir(parents=True)
    binary.write_text("", encoding="utf-8")
    tools._PREFIXES[tools.RUFF] = tmp_path / "prefix"

    def time_out(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="ruff", timeout=1)

    monkeypatch.setattr(subprocess, "run", time_out)
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) is None
    assert "ruff" in tools.skipped()


def test_a_lookup_that_spends_the_deadline_starts_no_analyzer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = _write_config(tmp_path)

    def slow_lookup(_pin: str) -> None:
        tools.deadline(0)

    def refuse(*_args: object) -> None:
        raise AssertionError("an analyzer was started after the deadline")

    monkeypatch.setattr(tools, "_prefix", slow_lookup)
    monkeypatch.setattr(tools, "_launch", refuse)
    tools.deadline(30)
    assert tools.ruff(tmp_path / "m.py", CLEAN, config) is None


NOT_TEXT = st.one_of(st.none(), st.integers(), st.booleans())
NOT_INT = st.one_of(st.none(), st.text(), st.floats(allow_nan=False))
NOT_LOCATION = st.one_of(st.none(), st.text(), st.integers(), st.lists(st.integers()))
RUFF_LOCATION = st.fixed_dictionaries({"row": st.integers()})
VALID_RUFF_ROW = st.fixed_dictionaries({"code": st.text(), "message": st.text(), "location": RUFF_LOCATION})
MALFORMED_RUFF_ROW = st.one_of(
    st.fixed_dictionaries({"message": st.text(), "location": RUFF_LOCATION}),
    st.fixed_dictionaries({"code": st.text(), "location": RUFF_LOCATION}),
    st.fixed_dictionaries({"code": st.text(), "message": st.text()}),
    st.fixed_dictionaries({"code": NOT_TEXT, "message": st.text(), "location": RUFF_LOCATION}),
    st.fixed_dictionaries({"code": st.text(), "message": NOT_TEXT, "location": RUFF_LOCATION}),
    st.fixed_dictionaries({"code": st.text(), "message": st.text(), "location": NOT_LOCATION}),
    st.fixed_dictionaries({"code": st.text(), "message": st.text(), "location": st.fixed_dictionaries({"row": NOT_INT})}),
)
RUFF_ENTRY = st.one_of(VALID_RUFF_ROW.map(lambda row: (row, True)), MALFORMED_RUFF_ROW.map(lambda row: (row, False)))
REPORT_TEXT_FIELDS = {"path": st.text(), "line_start": st.integers(), "complexity": st.integers()}
VALID_COMPLEXITY_ROW = st.fixed_dictionaries(REPORT_TEXT_FIELDS)
MALFORMED_COMPLEXITY_ROW = st.one_of(
    st.fixed_dictionaries({**REPORT_TEXT_FIELDS, "path": NOT_TEXT}),
    st.fixed_dictionaries({**REPORT_TEXT_FIELDS, "line_start": NOT_INT}),
    st.fixed_dictionaries({**REPORT_TEXT_FIELDS, "complexity": NOT_INT}),
    st.fixed_dictionaries({**REPORT_TEXT_FIELDS, "complexity": st.booleans()}),
    st.fixed_dictionaries({"path": st.text(), "line_start": st.integers()}),
)
COMPLEXITY_ENTRY = st.one_of(VALID_COMPLEXITY_ROW.map(lambda row: (row, True)), MALFORMED_COMPLEXITY_ROW.map(lambda row: (row, False)))


@settings(max_examples=200)
@given(entries=st.lists(RUFF_ENTRY, min_size=1))
def test_ruff_returns_exactly_the_valid_rows_or_none(entries: list[tuple[dict, bool]]) -> None:
    rows = [row for row, _ in entries]
    expected = rows if all(valid for _, valid in entries) else None
    fake = subprocess.CompletedProcess([], 1, stdout=json.dumps(rows), stderr="")
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(tools, "_run", return_value=fake):
        assert tools.ruff(Path("m.py"), CLEAN, _write_config(Path(folder))) == expected


@settings(max_examples=200)
@given(entries=st.lists(COMPLEXITY_ENTRY, min_size=1))
def test_complexity_maps_the_valid_rows_or_returns_none(entries: list[tuple[dict, bool]]) -> None:
    rows = [row for row, _ in entries]
    expected: dict[str, dict[int, int]] | None = None
    if all(valid for _, valid in entries):
        expected = {"m.py": {}}
        for row in rows:
            expected.setdefault(Path(row["path"]).name, {})[row["line_start"]] = row["complexity"]
    content = json.dumps(rows).encode()

    def write_report(arguments: list[str], cwd: Path, stdin: str | None = None, timeout: int = 0) -> subprocess.CompletedProcess[str]:
        Path(arguments[arguments.index("--output") + 1]).write_bytes(content)
        return subprocess.CompletedProcess(arguments, 0, "", "")

    with mock.patch.object(tools, "_run", side_effect=write_report):
        assert tools.complexity({"m.py": CLEAN}) == expected


def test_complexity_measures_a_function_marked_with_the_ignore_comment() -> None:
    source = "def b(x):  # complexipy: ignore 1\n    if x:\n        return 1\n    return 2\n"
    assert tools.complexity({"n.py": source}) == {"n.py": {1: 1}}


@pytest.mark.parametrize(
    "row",
    [
        {"code": "F401", "message": "m", "location": {}},
        {"code": "F401", "message": "m", "location": "x"},
        {"code": "F401", "location": {"row": 1}},
        {"code": "F401", "message": 3, "location": {"row": 1}},
    ],
    ids=["empty-location", "text-location", "no-message", "int-message"],
)
def test_ruff_returns_none_for_a_row_missing_a_key_findings_reads(row: dict) -> None:
    fake = subprocess.CompletedProcess([], 1, stdout=json.dumps([row]), stderr="")
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(tools, "_run", return_value=fake):
        assert tools.ruff(Path("m.py"), CLEAN, _write_config(Path(folder))) is None


@pytest.mark.parametrize("complexity", ["3", True], ids=["text", "bool"])
def test_complexity_returns_none_for_a_row_whose_complexity_is_not_an_int(complexity: object) -> None:
    rows = [{"path": "m.py", "line_start": 1, "complexity": complexity}]

    def write_report(arguments: list[str], cwd: Path, stdin: str | None = None, timeout: int = 0) -> subprocess.CompletedProcess[str]:
        Path(arguments[arguments.index("--output") + 1]).write_text(json.dumps(rows), encoding="utf-8")
        return subprocess.CompletedProcess(arguments, 0, "", "")

    with mock.patch.object(tools, "_run", side_effect=write_report):
        assert tools.complexity({"m.py": CLEAN}) is None
