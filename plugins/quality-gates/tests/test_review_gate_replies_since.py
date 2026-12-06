import json
from pathlib import Path

import pytest

from quality_gates import review_gate


def assistant(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"last_assistant_message": "report"}, ["report"]),
        ({"last_assistant_message": ""}, [""]),
        ({}, [""]),
    ],
)
def test_replies_since_without_transcript_returns_the_last_message(payload: dict, expected: list[str]) -> None:
    assert review_gate._replies_since(payload, 0) == expected


def test_replies_since_puts_the_transcript_replies_before_the_last_message(tmp_path: Path) -> None:
    transcript = tmp_path / "main.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n" + assistant("said") + "\n", encoding="utf-8")
    payload = {"transcript_path": str(transcript), "last_assistant_message": "report"}
    assert review_gate._replies_since(payload, 0) == ["", "said", "report"]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({}, None),
        ({"transcript_path": ""}, None),
        ({"transcript_path": "/work/main.jsonl"}, Path("/work/main.jsonl")),
    ],
)
def test_transcript_path_is_none_without_a_path(payload: dict, expected: Path | None) -> None:
    assert review_gate._transcript_path(payload) == expected


def test_size_of_no_transcript_is_zero() -> None:
    assert review_gate._size(None) == 0


def test_size_of_a_missing_transcript_is_zero(tmp_path: Path) -> None:
    assert review_gate._size(tmp_path / "missing.jsonl") == 0


def test_size_is_the_byte_count_of_the_transcript(tmp_path: Path) -> None:
    transcript = tmp_path / "main.jsonl"
    transcript.write_bytes(b"abcde")
    assert review_gate._size(transcript) == 5


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"offset": 7}, 7, id="test_start_uses_the_recorded_offset"),
        pytest.param({}, 0, id="test_start_without_a_transcript_is_zero"),
    ],
)
def test_start_without_a_transcript_file(payload: dict, expected: int) -> None:
    assert review_gate._start(payload, None) == expected


@pytest.mark.parametrize(
    ("payload", "content", "expected"),
    [
        pytest.param({}, "a\nbb\n", 0, id="test_start_without_a_mark_is_zero"),
        pytest.param({"mark": 2}, "a\nbb\nccc\n", 5, id="test_start_converts_a_line_mark_into_bytes"),
    ],
)
def test_start_with_a_transcript_file(tmp_path: Path, payload: dict, content: str, expected: int) -> None:
    transcript = tmp_path / "main.jsonl"
    transcript.write_text(content, encoding="utf-8")
    assert review_gate._start(payload, transcript) == expected


def test_offset_of_a_missing_file_is_zero(tmp_path: Path) -> None:
    assert review_gate._offset_of_line(tmp_path / "missing.jsonl", 3) == 0


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(None, id="test_lines_from_without_a_transcript_is_empty"),
        pytest.param("missing.jsonl", id="test_lines_from_a_missing_file_is_empty"),
    ],
)
def test_lines_from_nothing_is_empty(tmp_path: Path, name: str | None) -> None:
    transcript = None if name is None else tmp_path / name
    assert review_gate._lines_from(transcript, 0) == []


@pytest.mark.parametrize(
    ("content", "offset", "expected"),
    [
        pytest.param(b"a\nbb\n", 2, ["bb"], id="test_lines_from_reads_after_the_offset"),
        pytest.param(b"ok\xff\nline\n", 0, ["ok�", "line"], id="test_lines_from_replaces_bytes_that_are_not_utf8"),
    ],
)
def test_lines_from_a_transcript(tmp_path: Path, content: bytes, offset: int, expected: list[str]) -> None:
    transcript = tmp_path / "main.jsonl"
    transcript.write_bytes(content)
    assert review_gate._lines_from(transcript, offset) == expected
