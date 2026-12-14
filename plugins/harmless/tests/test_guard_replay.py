"""Tests for the replay of past Bash calls through the guards."""

import json
import shlex
from pathlib import Path

import pytest
from guardlib.replay import Report, bash_calls, main, replay


def _bash(command: str) -> dict[str, object]:
    return {"type": "tool_use", "name": "Bash", "input": {"command": command}}


def _record(*items: object, cwd: str = "/repo") -> str:
    return json.dumps({"cwd": cwd, "message": {"content": list(items)}})


def _write(folder: Path, lines: list[str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path: Path = folder / "session.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def _nested_bash(depth: int) -> str:
    code: str = "echo ok"
    for _ in range(depth):
        code = "bash -c " + shlex.quote(code)
    return code


def test_bash_calls_keeps_only_bash_calls_with_cwd(tmp_path: Path) -> None:
    read: dict[str, object] = {"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}}
    root: Path = _write(
        tmp_path,
        [
            _record(_bash("rm -rf src"), cwd="/repo/app"),
            _record(_bash("ls"), cwd="/repo/app"),
            _record(read, cwd="/repo/app"),
            "not json",
        ],
    )
    assert bash_calls(root) == [("rm -rf src", "/repo/app"), ("ls", "/repo/app")]


def test_bash_calls_drops_repeated_pairs(tmp_path: Path) -> None:
    root: Path = _write(tmp_path, [_record(_bash("ls")), _record(_bash("ls"))])
    assert bash_calls(root) == [("ls", "/repo")]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(json.dumps({"message": {"content": [_bash("ls")]}}), [("ls", "")], id="missing-cwd"),
        pytest.param(json.dumps({"message": {"content": "text"}}), [], id="content-not-list"),
        pytest.param(json.dumps([1, 2]), [], id="not-an-object"),
        pytest.param(json.dumps({"message": {"content": [_bash(" ")]}}), [(" ", "")], id="blank-command"),
    ],
)
def test_bash_calls_tolerates_odd_records(tmp_path: Path, line: str, expected: list[tuple[str, str]]) -> None:
    root: Path = _write(tmp_path, [line])
    assert bash_calls(root) == expected


def test_bash_calls_skips_unreadable_files(tmp_path: Path) -> None:
    (tmp_path / "broken.jsonl").mkdir()
    _write(tmp_path / "project", [_record(_bash("ls"))])
    assert bash_calls(tmp_path) == [("ls", "/repo")]


def test_replay_flags_rm_and_secret_read(tmp_path: Path) -> None:
    root: Path = _write(
        tmp_path,
        [_record(_bash("rm -rf src")), _record(_bash("cat .env")), _record(_bash("echo ok"))],
    )
    report: Report = replay(root)
    assert report.calls == 3
    assert [flag.operation for flag in report.flags] == ["rm", "secret-path"]


@pytest.mark.parametrize(
    ("command", "operation"),
    [
        pytest.param("rm -rf 'x", "unparsed", id="bad-quotes"),
        pytest.param(_nested_bash(6), "too-deep", id="nested-six-deep"),
    ],
)
def test_replay_reports_unparsed_and_too_deep(tmp_path: Path, command: str, operation: str) -> None:
    root: Path = _write(tmp_path, [_record(_bash(command))])
    assert [flag.operation for flag in replay(root).flags] == [operation]


def test_replay_shows_newlines_and_cuts_long_commands(tmp_path: Path) -> None:
    root: Path = _write(
        tmp_path,
        [_record(_bash("rm -rf src\nls")), _record(_bash("rm -rf " + "a" * 300))],
    )
    shown: list[str] = [flag.command for flag in replay(root).flags]
    assert shown == ["rm -rf src⏎ls", ("rm -rf " + "a" * 300)[:200]]


def test_main_prints_flags_and_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _write(
        tmp_path,
        [_record(_bash("rm -rf src")), _record(_bash("cat .env")), _record(_bash("echo ok"))],
    )
    assert main(["--root", str(root)]) == 0
    lines: list[str] = capsys.readouterr().out.splitlines()
    assert lines[:2] == ["rm\t/repo\trm -rf src", "secret-path\t/repo\tcat .env"]
    assert lines[2] == "3 calls, 2 flagged (66.67%): rm 1, secret-path 1"


def test_main_summary_without_calls(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "0 calls, 0 flagged (0.00%): \n"


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("rm -rf /var/tmp/work/out", id="temp-target"),
        pytest.param("rm -rf node_modules .venv-3.12", id="disposable-targets"),
        pytest.param("git commit -m wip", id="commit-is-a-scan"),
        pytest.param("git push --force-with-lease origin feat", id="lease-needs-remote-state"),
    ],
)
def test_replay_skips_what_passes_without_repo_state(tmp_path: Path, command: str) -> None:
    (tmp_path / "t.jsonl").write_text(_record(_bash(command)) + "\n")
    assert replay(tmp_path).flags == ()
