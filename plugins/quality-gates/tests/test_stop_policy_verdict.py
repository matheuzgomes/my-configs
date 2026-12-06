import json
import tempfile
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import given, settings, strategies as st

from quality_gates import stop_policy


def _transcript(path: Path, text: str) -> Path:
    entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
    path.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("seen", "unjustified", "hard", "expected"),
    [
        pytest.param({"a": 2}, ("a",), (), stop_policy.Verdict.JUSTIFY, id="unjustified-releasable-key-asks-for-a-line"),
        pytest.param({"a": 2}, (), (), stop_policy.Verdict.FIX, id="releasable-key-with-a-line-is-only-fixed"),
        pytest.param({"a": stop_policy.BLOCKS}, (), (), stop_policy.Verdict.JUSTIFY, id="releasable-key-at-last-block-asks-for-a-line"),
        pytest.param({"a": 2}, (), ("a",), stop_policy.Verdict.FIX, id="hard-key-is-only-fixed"),
    ],
)
def test_verdict_asks_for_a_line_only_when_a_releasable_key_is_unjustified_or_at_its_last_block(
    seen: dict[str, int], unjustified: tuple[str, ...], hard: tuple[str, ...], expected: stop_policy.Verdict
) -> None:
    assert stop_policy._verdict(seen, ("a",), (), hard, unjustified) == expected


def test_last_reply_reads_the_agent_transcript_before_the_main_one(tmp_path: Path) -> None:
    agent = _transcript(tmp_path / "agent.jsonl", "from the agent")
    main = _transcript(tmp_path / "main.jsonl", "from the main transcript")
    payload = {"agent_transcript_path": str(agent), "transcript_path": str(main)}
    assert stop_policy.last_reply(payload) == "from the agent"


def test_last_reply_is_empty_without_any_transcript_path() -> None:
    assert stop_policy.last_reply({}) == ""


def test_last_reply_is_empty_when_the_transcript_is_missing(tmp_path: Path) -> None:
    assert stop_policy.last_reply({"transcript_path": str(tmp_path / "missing.jsonl")}) == ""


def test_last_reply_is_empty_when_the_transcript_has_no_assistant_text(tmp_path: Path) -> None:
    path = tmp_path / "main.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n", encoding="utf-8")
    assert stop_policy.last_reply({"transcript_path": str(path)}) == ""


def test_last_reply_decodes_invalid_utf8_with_replacement_characters(tmp_path: Path) -> None:
    path = tmp_path / "main.jsonl"
    path.write_bytes(b'{"type": "assistant", "message": {"content": [{"type": "text", "text": "ok \xff"}]}}\n')
    assert stop_policy.last_reply({"transcript_path": str(path)}) == "ok �"


def test_lines_backwards_yields_every_line_from_the_last_across_blocks(tmp_path: Path) -> None:
    path = tmp_path / "long.log"
    lines = [b"line %d " % index + b"x" * 90 for index in range(2000)]
    path.write_bytes(b"\n".join(lines))
    assert list(stop_policy.lines_backwards(path)) == lines[::-1]


def test_lines_backwards_keeps_the_first_line_when_the_file_is_one_block_plus_one_byte(tmp_path: Path) -> None:
    path = tmp_path / "edge.log"
    body = b"x" * (2 * stop_policy.BLOCK_BYTES - 1)
    path.write_bytes(b"A\n" + body)
    assert list(stop_policy.lines_backwards(path)) == [body, b"A"]


@settings(max_examples=200)
@given(st.binary())
def test_lines_backwards_matches_split_for_any_content(content: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(stop_policy, "BLOCK_BYTES", 3):
        path = Path(folder) / "content.bin"
        path.write_bytes(content)
        assert list(stop_policy.lines_backwards(path)) == content.split(b"\n")[::-1]
