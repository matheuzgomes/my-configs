"""productdoc.sh snippet prints a code fence copied from git, ready to paste into a productdoc page."""

from pathlib import Path

import pytest
from conftest import Commit

import productdoc_snippet
from productdoc_snippet import SnippetError, diff_fence, source_fence

SOURCE = "class A:\n    def f(self):\n        x = 1\n        if x:\n            return x\n        return 0\n"
CHANGED = SOURCE.replace("x = 1", "x = 2")


def run(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """Runs the snippet command from inside the repository and returns its exit code, stdout and stderr."""
    monkeypatch.chdir(repo)
    code = productdoc_snippet.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_source_fence_holds_the_dedented_lines_and_their_link(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    fence = source_fence(repo, sha, "src/a.py", (2, 5))

    assert fence == (
        f"```python [src/a.py em {sha}, linhas 2 a 5]\n"
        "def f(self):\n"
        "    x = 1\n"
        "    if x:\n"
        "        return x\n"
        "```\n"
        "\n"
        f"- [[{sha}:src/a.py#L2-L5]]\n"
    )


def test_a_highlight_ends_the_fence_title(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    fence = source_fence(repo, sha, "src/a.py", (2, 5), highlight="2,4")

    assert fence.splitlines()[0] == f"```python [src/a.py em {sha}, linhas 2 a 5] {{2,4}}"


def test_the_working_tree_is_read_from_disk_and_linked_without_a_sha(repo: Path, commit: Commit) -> None:
    commit({"src/a.py": SOURCE})
    (repo / "src/a.py").write_text(CHANGED)

    fence = source_fence(repo, "WORKTREE", "src/a.py", (3, 3))

    assert fence == "```python [src/a.py no working tree, linhas 3 a 3]\nx = 2\n```\n\n- [[src/a.py#L3-L3]]\n"


def test_main_prints_the_fence_and_exits_zero(repo: Path, commit: Commit, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sha = commit({"src/a.py": SOURCE})

    code, out, err = run(repo, monkeypatch, capsys, sha, "src/a.py", "6", "6")

    assert (code, out, err) == (0, f"```python [src/a.py em {sha}, linhas 6 a 6]\nreturn 0\n```\n\n- [[{sha}:src/a.py#L6-L6]]\n", "")


@pytest.mark.parametrize(
    ("path", "start", "end", "message"),
    [("src/a.py", "2", "7", "src/a.py has 6 lines at {sha}"), ("src/b.py", "1", "2", "src/b.py does not exist at {sha}")],
)
def test_a_range_the_revision_does_not_hold_is_refused(
    repo: Path, commit: Commit, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], path: str, start: str, end: str, message: str
) -> None:
    sha = commit({"src/a.py": SOURCE})

    code, out, err = run(repo, monkeypatch, capsys, sha, path, start, end)

    assert (code, out, err) == (1, "", f"productdoc.sh snippet: {message.format(sha=sha)}\n")


@pytest.mark.parametrize("argv", [[], ["HEAD", "src/a.py", "1"], ["HEAD", "src/a.py", "one", "2"], ["HEAD", "src/a.py", "3", "2"], ["a..b"]])
def test_wrong_arguments_exit_two(repo: Path, commit: Commit, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    commit({"src/a.py": SOURCE})

    code, out, _ = run(repo, monkeypatch, capsys, *argv)

    assert (code, out) == (2, "")


def test_wrong_arguments_exit_two_outside_a_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    assert run(tmp_path, monkeypatch, capsys) == (2, "", f"{productdoc_snippet.USAGE}\n")


def test_diff_fence_holds_the_hunks_and_one_link_per_hunk(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": CHANGED})

    fence = diff_fence(repo, base, head, "src/a.py")

    assert fence == (
        f"```diff:src/a.py [{base}..{head}]\n"
        "@@ -1,6 +1,6 @@\n"
        " class A:\n"
        "     def f(self):\n"
        "-        x = 1\n"
        "+        x = 2\n"
        "         if x:\n"
        "             return x\n"
        "         return 0\n"
        "```\n"
        "\n"
        f"- [[{head}:src/a.py#L1-L6]]\n"
    )


def test_main_prints_a_diff_fence_for_a_range(repo: Path, commit: Commit, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": CHANGED})

    code, out, _ = run(repo, monkeypatch, capsys, f"{base}..{head}", "src/a.py")

    assert (code, out.splitlines()[0]) == (0, f"```diff:src/a.py [{base}..{head}]")


def test_a_diff_against_the_working_tree_links_without_a_sha(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    (repo / "src/a.py").write_text(CHANGED)

    fence = diff_fence(repo, base, "WORKTREE", "src/a.py")

    assert (fence.splitlines()[0], fence.splitlines()[-1]) == (f"```diff:src/a.py [{base}..WORKTREE]", "- [[src/a.py#L1-L6]]")


def test_a_hunk_that_only_removes_lines_links_its_start_line(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": ""})

    fence = diff_fence(repo, base, head, "src/a.py")

    assert (fence.splitlines()[1], fence.splitlines()[-1]) == ("@@ -1,6 +0,0 @@", f"- [[{head}:src/a.py#L1]]")


def test_a_file_deleted_at_head_links_to_the_base(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE, "src/keep.py": "x = 1\n"})
    head = commit({"src/a.py": None})

    fence = diff_fence(repo, base, head, "src/a.py")

    assert (fence.splitlines()[0], fence.splitlines()[-1]) == (f"```diff:src/a.py [{base}..{head}]", f"- [[{base}:src/a.py#L1-L6]]")


def test_a_renamed_path_is_refused(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": None, "src/b.py": SOURCE})

    with pytest.raises(SnippetError, match="^renamed path: run snippet on each side$"):
        diff_fence(repo, base, head, "src/a.py")


@pytest.mark.parametrize(
    ("name", "language"),
    [("a.py", "python"), ("a.ts", "ts"), ("a.tsx", "tsx"), ("a.js", "js"), ("a.mjs", "js"), ("a.sh", "sh"), ("a.json", "json"), ("a.md", "md"), ("a.toml", "text")],
)
def test_the_language_comes_from_the_extension(repo: Path, commit: Commit, name: str, language: str) -> None:
    sha = commit({name: "x\n"})

    fence = source_fence(repo, sha, name, (1, 1))

    assert fence.splitlines()[0] == f"```{language} [{name} em {sha}, linhas 1 a 1]"
