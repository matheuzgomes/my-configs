import subprocess
from pathlib import Path

import pytest

from quality_gates import trace
from quality_gates.trace import PENDING, RELEASED, block, guard, published, record, settle
from test_trace import PENDING_A, REFUSAL, found


def owe(top: Path, rule: str, kind: str, note: str = "") -> None:
    record(kind, [(found(top / "src" / "a.py", rule), note)])


def test_settle_clears_pending_entries_of_a_repository_after_one_with_no_trace(repository: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    owe(other, "no-comments", PENDING)
    settle(repository, {"."})
    settle(other, {".", "src/a.py"})
    assert block(other) == ""


def test_settle_keeps_pending_entries_of_files_it_did_not_judge(repository: Path) -> None:
    record(PENDING, [(found(repository / "src" / "a.py"), "the note")])
    settle(repository, {".", "src/b.py"})
    assert block(repository) == PENDING_A


def test_settle_keeps_a_pending_entry_bound_to_a_branch(repository: Path) -> None:
    record(PENDING, [(found(repository / "src" / "a.py"), "the note")])
    published("gh pr create --title t", str(repository), "https://github.com/o/r/pull/1")
    settle(repository, {"src/a.py"})
    assert block(repository) == PENDING_A


def test_guard_does_not_match_a_token_across_the_end_of_the_command(repository: Path) -> None:
    owe(repository, "noXX", RELEASED)
    command = "gh pr create --title src/a.py: no"
    assert guard(command, str(repository)) == REFUSAL + "## Quality gates\nLet through without a fix:\n- src/a.py: noXX"


def test_published_outside_a_repository_is_a_no_op(tmp_path: Path) -> None:
    command = "gh pr create --title t"
    assert published(command, str(tmp_path), "https://github.com/o/r/pull/1") is None


def test_sole_owing_ignores_paths_outside_any_repository(repository: Path, tmp_path: Path) -> None:
    owe(repository, "no-comments", RELEASED)
    assert trace._sole_owing([tmp_path / "loose.py", repository / "src" / "a.py"]) == repository.resolve()


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("gh pr create --title t; cd /other", None),
        ('cd "sub" && gh pr create', Path("/w/sub")),
        ("cd XXsubXX && gh pr create", Path("/w/XXsubXX")),
    ],
)
def test_cd_target_reads_only_the_moves_before_the_pull_request(command: str, expected: Path | None) -> None:
    assert trace._cd_target(command, Path("/w")) == expected


@pytest.mark.parametrize(
    ("note", "expected"),
    [("", "- src/a.py: no-comments"), ("the note", "- src/a.py: no-comments — the note")],
)
def test_line_appends_the_note_only_when_there_is_one(note: str, expected: str) -> None:
    assert trace._line({"file": "src/a.py", "rule": "no-comments", "note": note}) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("gh pr create --title t", ""),
        ("gh pr edit 1 --body-file missing.md", ""),
    ],
)
def test_body_file_text_is_empty_without_a_readable_body_file(command: str, expected: str, tmp_path: Path) -> None:
    assert trace._body_file_text(command, tmp_path) == expected
