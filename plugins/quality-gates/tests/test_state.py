import json
import os
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from quality_gates import environment
from quality_gates.stop_policy import BLOCK_BYTES, Decision, Verdict, last_reply, log_block
from quality_gates.state import MAIN, SESSION_FIELDS, Session, _load, data_folder, prune, safe_name, session
from quality_gates.violation import Violation

DAY = 86_400
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(),
    lambda children: st.lists(children) | st.dictionaries(st.text(), children),
)
JSON_DOCUMENTS = JSON_VALUES.map(lambda value: json.dumps(value).encode())
RECORD_DOCUMENTS = st.dictionaries(st.sampled_from(sorted(SESSION_FIELDS)), JSON_VALUES).map(
    lambda record: json.dumps(record).encode()
)


def age(path: Path, days: int) -> None:
    moment = time.time() - days * DAY
    os.utime(path, (moment, moment))


def assistant(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


def write_transcript(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def sessions(plugin_data: Path) -> Path:
    folder = plugin_data / "sessions"
    folder.mkdir(parents=True)
    return folder


def test_prune_deletes_old_session_files_and_keeps_fresh_ones_and_other_files(sessions: Path):
    for name in ("old.json", "old.lock", "old.tmp"):
        (sessions / name).write_text("{}", encoding="utf-8")
        age(sessions / name, 20)
    (sessions / "fresh.json").write_text("{}", encoding="utf-8")
    (sessions / "notes.txt").write_text("keep", encoding="utf-8")
    age(sessions / "notes.txt", 20)
    prune(days=14)
    assert sorted(path.name for path in sessions.iterdir()) == ["fresh.json", "notes.txt"]


@pytest.mark.parametrize(
    ("identifier", "name"),
    [
        pytest.param("../x", "___x", id="test_safe_name_of_a_path_like_id_keeps_no_separator_or_dot"),
        pytest.param("", "unknown", id="test_safe_name_of_an_empty_id_is_unknown"),
    ],
)
def test_safe_name(identifier: str, name: str) -> None:
    assert safe_name(identifier) == name


@pytest.mark.parametrize(
    "folder",
    [
        pytest.param("sessions", id="test_prune_without_a_sessions_folder_does_nothing"),
        pytest.param("reports", id="test_prune_without_a_reports_folder_does_nothing"),
    ],
)
def test_prune_without_a_folder_does_nothing(plugin_data: Path, folder: str) -> None:
    prune(days=14)
    assert not (plugin_data / folder).exists()


@pytest.mark.parametrize(
    ("folder", "stale", "fresh"),
    [
        pytest.param("reports", ["old.xml"], "fresh.xml", id="test_prune_deletes_old_reports_and_keeps_fresh_ones"),
        pytest.param(
            "traces",
            ["old.json", "old.lock", "old.tmp"],
            "fresh.json",
            id="test_prune_deletes_old_trace_files_and_keeps_fresh_ones",
        ),
    ],
)
def test_prune_deletes_old_files_and_keeps_fresh_ones(
    plugin_data: Path, folder: str, stale: list[str], fresh: str
) -> None:
    path = plugin_data / folder
    path.mkdir(parents=True)
    for name in stale:
        (path / name).write_text("{}", encoding="utf-8")
        age(path / name, 20)
    (path / fresh).write_text("{}", encoding="utf-8")
    prune(days=14)
    assert [item.name for item in path.iterdir()] == [fresh]


def test_prune_deletes_old_dryer_cache_entries_and_keeps_fresh_ones_and_their_folder(plugin_data: Path):
    folder = plugin_data / "dryer" / "abcd"
    folder.mkdir(parents=True)
    (folder / "old").write_bytes(b"QGD1")
    age(folder / "old", 15)
    (folder / "fresh").write_bytes(b"QGD1")
    prune(days=14)
    assert sorted(path.name for path in folder.iterdir()) == ["fresh"]
    assert folder.is_dir()


def test_prune_without_a_dryer_folder_still_prunes_sessions(sessions: Path, plugin_data: Path):
    (sessions / "old.json").write_text("{}", encoding="utf-8")
    age(sessions / "old.json", 20)
    prune(days=14)
    assert not (sessions / "old.json").exists()
    assert not (plugin_data / "dryer").exists()


def test_prune_keeps_a_dryer_cache_entry_that_was_read_recently(plugin_data: Path):
    folder = plugin_data / "dryer" / "abcd"
    folder.mkdir(parents=True)
    entry = folder / "entry"
    entry.write_bytes(b"QGD1")
    age(entry, 15)
    os.utime(entry)
    prune(days=14)
    assert entry.read_bytes() == b"QGD1"


def test_log_block_appends_one_utc_line_per_call(plugin_data: Path):
    violations = [
        Violation("src/a.py", 1, "C901", "too complex", "total"),
        Violation("src/b.py", 2, "C901", "too complex", "other"),
        Violation("src/a.py", 3, "F401", "unused", "os"),
    ]
    decision = Decision(Verdict.FIX, {"seen": {"k1": 1, "k2": 2}})
    log_block("s1", "main", decision, violations)
    log_block("s1", "main", Decision(Verdict.JUSTIFY, {"seen": {"k1": 3}}), violations[:1])
    entries = [json.loads(line) for line in (plugin_data / "blocks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 2
    assert [entry["verdict"] for entry in entries] == ["fix", "justify"]
    assert [entry["count"] for entry in entries] == [2, 3]
    assert entries[0]["rules"] == {"C901": 2, "F401": 1}
    assert entries[1]["rules"] == {"C901": 1}
    assert {entry["session"] for entry in entries} == {"s1"}
    assert {entry["agent"] for entry in entries} == {"main"}
    assert all(datetime.fromisoformat(entry["date"]).utcoffset() == timedelta(0) for entry in entries)
    assert all(datetime.fromisoformat(entry["date"]) <= datetime.now(UTC) for entry in entries)


def test_log_block_does_not_raise_when_the_data_folder_is_a_file(plugin_data: Path, monkeypatch: pytest.MonkeyPatch):
    blocked = plugin_data.parent / "not-a-folder"
    blocked.write_text("regular file", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(blocked))
    log_block("s1", "main", Decision(Verdict.FIX, {"seen": {"k": 1}}), [Violation("src/a.py", 1, "C901", "m", "x")])
    assert blocked.read_text(encoding="utf-8") == "regular file"


def test_last_reply_finds_the_final_reply_in_a_transcript_larger_than_two_blocks(tmp_path: Path):
    filler = [assistant(f"filler {number} " + "x" * 120) for number in range(2 * BLOCK_BYTES // 100)]
    path = write_transcript(tmp_path / "main.jsonl", [*filler, json.dumps({"type": "user", "message": {"content": "go"}}), assistant("the final reply")])
    assert path.stat().st_size > 2 * BLOCK_BYTES
    assert last_reply({"transcript_path": str(path)}) == "the final reply"


def test_last_reply_returns_a_reply_longer_than_one_block_intact(tmp_path: Path):
    text = "0123456789" * (BLOCK_BYTES // 5) + "END"
    path = write_transcript(tmp_path / "main.jsonl", [assistant("earlier"), assistant(text)])
    assert len(text) > BLOCK_BYTES
    assert last_reply({"transcript_path": str(path)}) == text


def test_last_reply_skips_trailing_lines_that_are_not_replies(tmp_path: Path):
    path = write_transcript(
        tmp_path / "main.jsonl",
        [assistant("the reply"), json.dumps({"type": "user", "message": {"content": "more"}}), json.dumps({"type": "system"}), "not json at all"],
    )
    assert last_reply({"transcript_path": str(path)}) == "the reply"


def test_last_reply_is_empty_for_a_missing_transcript(tmp_path: Path):
    assert last_reply({"transcript_path": str(tmp_path / "missing.jsonl")}) == ""


def test_a_stored_record_with_an_unknown_key_keeps_its_known_fields(sessions: Path):
    stored = {"originals": {"a.py": "x = 1\n"}, "clock": 4, "memo": {"key": "old"}}
    (sessions / "s1.json").write_text(json.dumps(stored), encoding="utf-8")
    with session("s1") as record:
        assert record.originals == {"a.py": "x = 1\n"}
        assert record.clock == 4


@pytest.mark.parametrize(
    ("stored", "failures"),
    [
        pytest.param(
            {"clock": 4},
            {},
            id="test_a_session_file_without_the_failure_fields_loads_them_empty",
        ),
        pytest.param(
            {"failures": ["tests.test_a::test_one"]},
            {"": ["tests.test_a::test_one"]},
            id="test_a_session_file_with_a_failure_list_keeps_it_as_the_failures_of_no_repository",
        ),
    ],
)
def test_a_session_file_loads_its_failure_fields(sessions: Path, stored: dict, failures: dict):
    (sessions / "s1.json").write_text(json.dumps(stored), encoding="utf-8")
    with session("s1") as record:
        assert record.failures == failures
        assert record.base == {}


def test_a_session_saved_with_one_run_keeps_it_as_the_run_of_no_repository(plugin_data: Path):
    with session("old") as record:
        record.clock = 3
    target = next((plugin_data / "sessions").glob("*.json"))
    saved = json.loads(target.read_text(encoding="utf-8"))
    saved["tested"] = {"at": 3, "green": True}
    target.write_text(json.dumps(saved), encoding="utf-8")
    with session("old") as record:
        assert record.tested == {"": {"at": 3, "green": True}}


def test_a_change_is_kept_per_repository_and_per_agent():
    record = Session()
    record.changed_by(MAIN, ["/r"])
    record.changed_by(MAIN, ["/r"])
    assert (record.edited_in, record.edited) == ({"/r": {MAIN: 2}}, {MAIN: 2})


def test_the_data_folder_comes_from_the_event_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", "/server/data")
    with environment.use({"CLAUDE_PLUGIN_DATA": "/event/data"}, "/"):
        assert data_folder() == Path("/event/data")


def test_without_plugin_data_the_data_folder_falls_inside_the_test_home(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_DATA")
    assert data_folder() == home / ".claude" / "plugins" / "data" / "quality-gates"


@pytest.mark.parametrize(
    "documents",
    [
        pytest.param(st.binary(), id="test_a_session_file_of_any_bytes_loads_as_a_session"),
        pytest.param(RECORD_DOCUMENTS, id="test_a_session_file_with_any_value_for_each_field_loads_as_a_session"),
    ],
)
@settings(max_examples=200)
@given(st.data())
def test_a_session_file_loads_as_a_session(documents: st.SearchStrategy[bytes], data: st.DataObject) -> None:
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "session.json"
        target.write_bytes(data.draw(documents))
        assert isinstance(_load(target), Session)


@pytest.mark.parametrize("tested", [None, 3])
def test_a_session_file_whose_tested_is_not_an_object_loads_it_empty(tmp_path: Path, tested: object):
    target = tmp_path / "session.json"
    target.write_text(json.dumps({"tested": tested}), encoding="utf-8")
    assert _load(target).tested == Session().tested


def test_a_session_saved_with_non_ascii_text_reads_it_back(plugin_data: Path):
    with session("s1") as record:
        record.originals["a.py"] = "café — ok"
    with session("s1") as record:
        assert record.originals == {"a.py": "café — ok"}
