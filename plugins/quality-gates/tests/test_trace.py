import subprocess
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from quality_gates import environment, trace
from quality_gates.trace import PENDING, RELEASED, UNCHECKED, block, forget_fixed, identities, judged_files, published, record, settle
from quality_gates.violation import Violation

HEADER = "## Quality gates\n"
RELEASED_A = HEADER + "Let through without a fix:\n- src/a.py: no-comments — the note"
PENDING_A = HEADER + "Still open when the session ended:\n- src/a.py: no-comments — the note"


def git(repository: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(repository), *arguments], check=True, capture_output=True)


def found(path: Path, rule: str = "no-comments", anchor: str = "anchor text") -> Violation:
    return Violation(str(path), 1, rule, "message", anchor)


@pytest.mark.parametrize(("cwd", "expected"), [("", Path("/w")), ("/p", Path("/p"))])
def test_folder_falls_back_to_the_event_cwd(cwd: str, expected: Path) -> None:
    with environment.use({}, "/w"):
        assert trace._folder(cwd) == expected


@pytest.fixture
def base(repository: Path) -> Path:
    git(
        repository,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-qm",
        "base",
    )
    return repository


def test_with_nothing_recorded_block_is_empty(base: Path):
    assert block(base) == ""


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        pytest.param(RELEASED, RELEASED_A, id="test_released_violation_is_listed_as_let_through"),
        pytest.param(PENDING, PENDING_A, id="test_pending_violation_is_listed_as_still_open"),
    ],
)
def test_recorded_violation_is_listed_under_its_status(base: Path, status: str, expected: str):
    record(status, [(found(base / "src" / "a.py"), "the note")])
    assert block(base) == expected


def test_an_unchecked_entry_is_listed_as_not_checked_and_outlives_a_settle(base: Path):
    record(UNCHECKED, [(found(base, rule="not-checked"), "the shell watch")])
    settle(base, {"."})
    assert block(base) == HEADER + "Not checked:\n- .: not-checked — the shell watch"


def test_violation_on_the_repository_root_has_the_file_dot(base: Path):
    record(RELEASED, [(found(base), "the note")])
    assert block(base) == HEADER + "Let through without a fix:\n- .: no-comments — the note"


def test_note_is_stored_on_one_line_and_cut_to_the_limit(base: Path):
    note = "first line\n\n  second   line " + "x" * 300
    record(RELEASED, [(found(base / "src" / "a.py"), note)])
    assert block(base) == (
        HEADER
        + "Let through without a fix:\n- src/a.py: no-comments — first line second line "
        + "x" * 177
    )


def test_block_reaches_a_shell_printf_unchanged(base: Path):
    note = "run `rm -rf x` and $(whoami) now"
    record(RELEASED, [(found(base / "src" / "a.py"), note)])
    text = block(base)
    assert text == HEADER + "Let through without a fix:\n- src/a.py: no-comments — run rm -rf x and (whoami) now"
    shown = subprocess.run(["sh", "-c", f'printf %s "{text}"'], capture_output=True, text=True, check=True)
    assert shown.stdout == text


def test_recording_the_same_violation_again_replaces_its_note(base: Path):
    record(RELEASED, [(found(base / "src" / "a.py"), "old note")])
    record(RELEASED, [(found(base / "src" / "a.py"), "new note")])
    assert block(base) == HEADER + "Let through without a fix:\n- src/a.py: no-comments — new note"


def test_settle_drops_pending_entries_and_keeps_released_ones(base: Path) -> None:
    record(PENDING, [(found(base / "src" / "a.py"), "pending note")])
    record(RELEASED, [(found(base / "src" / "kept.py"), "kept")])
    settle(base, {".", "src/a.py", "src/kept.py"})
    assert block(base) == HEADER + "Let through without a fix:\n- src/kept.py: no-comments — kept"


def test_settle_on_a_repository_without_a_trace_creates_no_trace_file(base: Path, plugin_data: Path) -> None:
    settle(base, {"."})
    assert sorted((plugin_data / "traces").glob("*.json")) == []


def test_forget_fixed_drops_only_the_released_entry_that_is_no_longer_present(base: Path):
    matched = found(base / "src" / "a.py", anchor="still here")
    fixed = base / "src" / "b.py"
    record(RELEASED, [(matched, "matched note")])
    record(RELEASED, [(found(fixed, anchor="fixed"), "fixed note")])
    record(PENDING, [(found(base / "src" / "c.py"), "pending note")])
    forget_fixed(base, identities([matched], base), judged_files([matched.path, str(fixed)], base))
    text = block(base)
    assert "src/a.py" in text
    assert "src/c.py" in text
    assert "src/b.py" not in text


@pytest.mark.parametrize(
    ("judged", "expected"),
    [
        pytest.param(
            {"src/b.py", "."},
            RELEASED_A,
            id="test_forget_fixed_keeps_a_released_entry_of_a_file_this_stop_did_not_judge",
        ),
        pytest.param(
            {"src/a.py", "."},
            "",
            id="test_forget_fixed_drops_a_released_entry_of_a_judged_file_that_no_longer_matches",
        ),
    ],
)
def test_forget_fixed_releases_an_entry_only_when_its_file_was_judged(base: Path, judged: set[str], expected: str):
    record(RELEASED, [(found(base / "src" / "a.py"), "the note")])
    forget_fixed(base, set(), judged)
    assert block(base) == expected


def test_judged_files_names_the_repository_files_inside_it_and_the_root(base: Path):
    assert judged_files([str(base / "src" / "a.py"), str(base.parent / "outside.py")], base) == {"src/a.py", "."}


def test_forget_fixed_on_a_repository_without_a_trace_creates_no_trace_file(base: Path, plugin_data: Path):
    forget_fixed(base, set(), set())
    assert sorted((plugin_data / "traces").glob("*.json")) == []


@pytest.mark.parametrize(
    ("command", "from_outside"),
    [
        pytest.param(
            "cd {base} && gh pr create --title x",
            True,
            id="test_published_binds_the_entries_of_a_repository_named_by_a_leading_cd",
        ),
        pytest.param(
            "gh pr create --title x",
            False,
            id="test_published_pull_request_binds_entries_to_its_branch",
        ),
    ],
)
def test_published_binds_entries_to_the_branch_of_the_pull_request(
    base: Path, tmp_path: Path, command: str, *, from_outside: bool
):
    record(RELEASED, [(found(base / "src" / "a.py"), "the note")])
    folder = tmp_path if from_outside else base
    published(command.format(base=base), str(folder), "https://github.com/o/r/pull/12\n")
    git(base, "checkout", "-q", "-b", "other")
    assert block(base) == ""
    git(base, "checkout", "-q", "-")
    assert block(base) == RELEASED_A


def test_published_without_a_pull_url_binds_nothing(base: Path):
    record(RELEASED, [(found(base / "src" / "a.py"), "the note")])
    published("gh pr create --title x", str(base), "error: no url here\n")
    git(base, "checkout", "-q", "-b", "other")
    assert block(base) == RELEASED_A


def test_violation_outside_any_repository_is_ignored(plugin_data: Path, tmp_path: Path):
    record(RELEASED, [(found(tmp_path / "loose" / "a.py"), "the note")])
    assert not (plugin_data / "traces").exists()


def test_cd_into_an_unknown_user_folder_names_no_folder(tmp_path: Path):
    command = "cd ~qg_no_such_user && gh pr create --title t --body b"
    assert trace._cd_target(command, tmp_path) is None


@settings(max_examples=300)
@given(text=st.text())
def test_cd_target_returns_a_path_or_none_for_any_text(text: str):
    with tempfile.TemporaryDirectory() as folder:
        for command in (text, "cd " + text + " && gh pr create --title t --body b"):
            result = trace._cd_target(command, Path(folder))
            assert result is None or isinstance(result, Path)


def test_branch_is_unknown_when_git_cannot_start(base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert trace._branch(base) == "HEAD"


@settings(max_examples=200)
@given(content=st.binary())
def test_load_returns_a_list_for_any_bytes(content: bytes):
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "trace.json"
        target.write_bytes(content)
        assert isinstance(trace._load(target), list)
