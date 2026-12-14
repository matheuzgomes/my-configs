"""The fence check compares each code fence of a productdoc page with the file it names in git."""

from pathlib import Path

import pytest
from conftest import Commit
from hypothesis import given, settings
from hypothesis import strategies as st

from productdoc_fences import Fence, Problem, fence_problems, read_fences
from productdoc_snippet import WORKTREE, source_fence

SOURCE = "class A:\n    def f(self):\n        x = 1\n        if x:\n            return x\n        return 0\n"
CHANGED = SOURCE.replace("x = 1", "x = 2")
NO_SOURCE = "fence without a source: use productdoc.sh snippet or mark it proposto"


def problems(page: str, root: Path) -> list[str]:
    """The problems of a page's text, rendered as `page:line: message`."""
    return [str(problem) for problem in fence_problems("p.md", read_fences(page), root)]


def test_read_fences_gives_line_language_title_and_body() -> None:
    page = "# T\n\n```python [src/a.py em abc1234, linhas 2 a 3] {1}\ndef f():\n    pass\n```\n"

    assert read_fences(page) == [Fence(line=3, info="python [src/a.py em abc1234, linhas 2 a 3] {1}", language="python", title="src/a.py em abc1234, linhas 2 a 3", body=["def f():", "    pass"])]


def test_a_fence_without_a_title_has_none() -> None:
    assert read_fences("```sh\nmake test\n```\n") == [Fence(line=1, info="sh", language="sh", title=None, body=["make test"])]


@settings(max_examples=200)
@given(st.text())
def test_read_fences_never_raises(text: str) -> None:
    assert isinstance(read_fences(text), list)


def test_problem_renders_page_line_and_message() -> None:
    assert str(Problem(page="p.md", line=4, message="m")) == "p.md:4: m"


def test_a_fence_that_matches_its_source_has_no_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})
    page = f"```python [src/a.py em {sha}, linhas 2 a 5] {{2}}\ndef f(self):\n    x = 1\n    if x:\n        return x\n# [!note L2 x] explica\n```\n"

    assert problems(page, repo) == []


@pytest.mark.parametrize(
    ("committed", "expected"),
    [(True, []), (False, ["p.md:1: the fence differs from src/a.py in the working tree, lines 2 to 5"])],
)
def test_a_fence_snippet_prints_is_checked_against_its_source(repo: Path, commit: Commit, *, committed: bool, expected: list[str]) -> None:
    sha = commit({"src/a.py": SOURCE})
    page = source_fence(repo, sha if committed else WORKTREE, "src/a.py", (2, 5))
    (repo / "src/a.py").write_text(CHANGED)

    assert problems(page, repo) == expected


def test_indentation_trailing_spaces_and_notes_do_not_count(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.ts": "  const a = 1\n  const b = 2\n"})
    page = f"```ts [src/a.ts em {sha}, linhas 1 a 2]\n      const a = 1   \n      const b = 2\n// [!note L1] nota\n```\n"

    assert problems(page, repo) == []


def test_a_fence_that_differs_from_its_source_is_a_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})
    page = f"texto\n\n```python [src/a.py em {sha}, linhas 2 a 3]\ndef f(self):\n    ok = update_email()\n```\n"

    assert problems(page, repo) == [f"p.md:3: the fence differs from src/a.py at {sha}, lines 2 to 3"]


def test_a_working_tree_fence_is_compared_with_the_file_on_disk(repo: Path, commit: Commit) -> None:
    commit({"src/a.py": SOURCE})
    (repo / "src/a.py").write_text(CHANGED)

    assert problems("```python [src/a.py no working tree, linhas 3 a 3]\nx = 2\n```\n", repo) == []
    assert problems("```python [src/a.py no working tree, linhas 3 a 3]\nx = 1\n```\n", repo) == ["p.md:1: the fence differs from src/a.py in the working tree, lines 3 to 3"]


def test_a_fence_naming_a_missing_file_is_a_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    assert problems(f"```python [src/b.py em {sha}, linhas 1 a 1]\nx\n```\n", repo) == [f"p.md:1: src/b.py does not exist at {sha}"]


def test_a_fence_past_the_end_of_its_file_is_a_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    assert problems(f"```python [src/a.py em {sha}, linhas 5 a 9]\nx\n```\n", repo) == [f"p.md:1: the fence differs from src/a.py at {sha}, lines 5 to 9"]


@pytest.mark.parametrize("info", ["python", "python [firebase.py]", "ts [qualquer título]", "text", "md", "json"])
def test_code_without_a_source_is_a_problem(repo: Path, info: str) -> None:
    assert problems(f"```{info}\nx = 1\n```\n", repo) == [f"p.md:1: {NO_SOURCE}"]


@pytest.mark.parametrize("info", ["sh", "bash", "console", "services diff", "mermaid", "mermaid diff [Fluxo]", "callstack [execute]", "changes", "flow [Criando]", "preview", "tsx [proposto: a cena]", "python [Interface proposto]"])
def test_commands_diagrams_and_proposed_code_need_no_source(repo: Path, info: str) -> None:
    assert problems(f"```{info}\nx = 1\n```\n", repo) == []


def test_a_diff_fence_whose_lines_exist_on_each_side_has_no_problem(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": CHANGED})
    page = f"```diff:src/a.py [{base}..{head}]\n@@ -1,6 +1,6 @@\n class A:\n-        x = 1\n+        x = 2\n```\n"

    assert problems(page, repo) == []


def test_an_added_line_missing_at_head_is_a_problem(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": CHANGED})
    page = f"```diff:src/a.py [{base}..{head}]\n@@ -1,6 +1,6 @@\n-        x = 1\n+        ok = update_email()\n```\n"

    assert problems(page, repo) == [f'p.md:4: line "        ok = update_email()" does not exist in src/a.py at {head}']


def test_a_removed_line_missing_at_base_is_a_problem(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    head = commit({"src/a.py": CHANGED})
    page = f"```diff:src/a.py [{base}..{head}]\n-        x = 9\n+        x = 2\n```\n"

    assert problems(page, repo) == [f'p.md:2: line "        x = 9" does not exist in src/a.py at {base}']


def test_a_diff_against_the_working_tree_reads_the_disk(repo: Path, commit: Commit) -> None:
    base = commit({"src/a.py": SOURCE})
    (repo / "src/a.py").write_text(CHANGED)

    assert problems(f"```diff:src/a.py [{base}..WORKTREE]\n-        x = 1\n+        x = 2\n```\n", repo) == []


def test_a_diff_fence_without_a_range_is_a_problem(repo: Path) -> None:
    assert problems("```diff:src/a.py\n+x\n```\n", repo) == [f"p.md:1: {NO_SOURCE}"]
