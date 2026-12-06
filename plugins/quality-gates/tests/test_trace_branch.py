import subprocess
from pathlib import Path

import pytest

from quality_gates import trace

COMPLETE_ENTRY = {"file": "a.py", "rule": "r", "anchor": "a", "note": "n", "kind": "k", "branch": "main"}


def _git(root: Path, *args: str | bytes) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True)


@pytest.mark.parametrize(
    ("branch", "expected"),
    [
        pytest.param("feature-x", "feature-x", id="test_branch_is_the_checked_out_branch"),
        pytest.param(
            b"caf\xe9",
            "caf�",
            id="test_a_branch_name_that_is_not_utf8_is_shown_with_replacement_characters",
        ),
    ],
)
def test_branch_is_the_checked_out_branch(repository: Path, branch: str | bytes, expected: str):
    _git(repository, "commit", "-q", "--allow-empty", "-m", "init")
    _git(repository, "checkout", "-q", "-b", branch)

    assert trace._branch(repository) == expected


def test_a_folder_outside_git_has_the_head_branch(tmp_path: Path):
    assert trace._branch(tmp_path) == "HEAD"


def test_a_failed_lookup_reports_head_even_when_it_printed_a_name(tmp_path: Path, monkeypatch):
    def failed(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=args, returncode=128, stdout="main\n", stderr="")

    monkeypatch.setattr(trace.subprocess, "run", failed)

    assert trace._branch(tmp_path) == "HEAD"


def test_trace_file_is_named_by_a_digest_under_traces(plugin_data: Path):
    assert trace._trace_file(Path("/srv/example")) == plugin_data / "traces" / "e17bd49c304ae4d4.json"


def test_load_keeps_only_entries_that_have_every_key(tmp_path: Path):
    target = tmp_path / "trace.json"
    target.write_text('[{"file": "a.py"}, 5, "text", {"file": "a.py", "rule": "r", "anchor": "a", "note": "n", "kind": "k", "branch": "main"}]', encoding="utf-8")

    assert trace._load(target) == [COMPLETE_ENTRY]
