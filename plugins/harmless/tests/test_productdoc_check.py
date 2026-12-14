"""productdoc.sh check: validate, then the content of every page, then a one-line summary."""

import tempfile
from pathlib import Path

import pytest
from conftest import Commit

import productdoc_check
from productdoc_check import check_pages, flow_states, link_problems, page_problems

SOURCE = "a = 1\nb = 2\nc = 3\n"
FLOW = "```flow [Criando a senha]\nmedia/C.preview.tsx#Empty\n  media/C.preview.tsx#WeakPassword: Digita\n    media/C.preview.tsx#AccountCreated: Clica\n    media/C.preview.tsx#CreateFailed: Clica\n```\n"


def rendered(problems: list[productdoc_check.Problem]) -> list[str]:
    """Each problem as `page:line: message`."""
    return [str(problem) for problem in problems]


def write_doc(root: Path, pages: dict[str, str]) -> Path:
    """Writes the pages into root/.scratch/productdoc/topic and returns that directory."""
    doc = root / ".scratch" / "productdoc" / "topic"
    doc.mkdir(parents=True)
    for name, text in pages.items():
        (doc / name).write_text(text)
    return doc


def test_a_link_to_existing_lines_has_no_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    assert link_problems("p.md", f"veja [[{sha}:src/a.py#L1-L3]] e [[{sha}:src/a.py]]\n", repo) == []


def test_a_link_to_an_unknown_commit_is_a_problem(repo: Path, commit: Commit) -> None:
    commit({"src/a.py": SOURCE})

    assert rendered(link_problems("p.md", "\n- [[fffffff:src/a.py#L1]]\n", repo)) == ["p.md:2: [[fffffff:src/a.py]]: commit fffffff does not exist"]


def test_a_link_to_a_missing_file_is_a_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    assert rendered(link_problems("p.md", f"[[{sha}:src/b.py#L1]]\n", repo)) == [f"p.md:1: [[{sha}:src/b.py]]: src/b.py does not exist at {sha}"]


def test_a_link_past_the_end_is_a_problem(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})

    assert rendered(link_problems("p.md", f"[[{sha}:src/a.py#L2-L4]]\n", repo)) == [f"p.md:1: [[{sha}:src/a.py]]: line 4 is past the end of src/a.py (3 lines) at {sha}"]


def test_a_link_without_a_sha_reads_the_working_tree(repo: Path, commit: Commit) -> None:
    commit({"src/a.py": SOURCE})
    (repo / "src/a.py").write_text(SOURCE + "d = 4\n")

    assert link_problems("p.md", "[[src/a.py#L4]]\n", repo) == []
    assert rendered(link_problems("p.md", "[[src/a.py#L5]]\n", repo)) == ["p.md:1: [[src/a.py]]: line 5 is past the end of src/a.py (4 lines) in the working tree"]


def test_a_link_inside_inline_code_is_text(repo: Path) -> None:
    assert link_problems("p.md", "o link `[[sha:path#L3-L9]]` embaixo\n", repo) == []


def test_a_link_to_a_symbol_is_left_to_the_viewer(repo: Path, commit: Commit) -> None:
    commit({"src/a.ts": "export const a = 1\n"})

    assert link_problems("p.md", "[[src/a.ts#a]]\n", repo) == []


@pytest.mark.parametrize("emoji", ["✅", "\U0001f680", "⭐", "⚠️"])
def test_an_emoji_in_the_text_is_a_problem(emoji: str) -> None:
    assert rendered(page_problems("p.md", f"# Título\n\nPronto {emoji}\n")) == [f'p.md:3: emoji on the page: "{emoji[0]}"']


def test_arrows_and_accents_are_not_emoji() -> None:
    assert page_problems("p.md", "# Ação\n\nA → B ≤ C, só texto: é, ç, ã, «aspas», 1.500 × 2.\n") == []


def test_an_emoji_inside_code_copied_from_a_source_is_kept() -> None:
    assert page_problems("p.md", "```python [src/a.py em abc1234, linhas 1 a 1]\nprint('✅')\n```\n") == []


def test_an_html_fence_is_a_problem() -> None:
    assert rendered(page_problems("p.md", "texto\n```html\n<b>x</b>\n```\n")) == ["p.md:2: html blocks are not allowed"]


@pytest.mark.parametrize(
    "status",
    ["Planejada.", "Em andamento.", "Pronta, sem commit.", "Feita no commit 1a2b3c4.", "Feita no commit `3fbee24b`.", "Feita nos commits 1a2b3c4 e 5d6e7f8.", "Feita nos commits `213ed91c` e `969809dd`.", "Feita nos commits 1a2b3c4, 5d6e7f8 e 9a0b1c2."],
)
def test_a_phase_page_with_a_listed_status_has_no_problem(status: str) -> None:
    assert page_problems("01-fase.md", f"# Fase 1: Fixar\n\n{status}\n\nTexto.\n") == []


@pytest.mark.parametrize("status", ["Pronta.", "Feita.", "Feita no commit.", "Status: planejada", "Feita nos commits 1a2b3c4.", "Texto sem status."])
def test_a_phase_page_with_another_status_is_a_problem(status: str) -> None:
    assert rendered(page_problems("01-fase.md", f"# Fase 1: Fixar\n\n{status}\n")) == [f'01-fase.md:3: status line not in the list: "{status}"']


def test_status_is_only_checked_on_phase_pages() -> None:
    assert page_problems("04-riscos.md", "# Riscos e prova\n\nTexto.\n") == []
    assert page_problems("README.md", "# Fase 1: no README\n\nTexto.\n") == []


def test_flow_states_lists_each_story_once_in_order(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(FLOW + "\n" + FLOW.replace("AccountCreated", "Outra"))

    assert flow_states(tmp_path) == ["Empty", "WeakPassword", "AccountCreated", "CreateFailed", "Outra"]


def test_a_document_without_flow_has_no_states(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# T\n")

    assert flow_states(tmp_path) == []


def test_check_pages_joins_the_problems_of_every_page(repo: Path, commit: Commit) -> None:
    sha = commit({"src/a.py": SOURCE})
    doc = write_doc(repo, {"README.md": f"# T\n\n[[{sha}:src/a.py#L9]]\n", "01-fase.md": "# Fase 1: X\n\nPlanejada.\n\n```python\nx\n```\n"})

    assert rendered(check_pages(doc, repo)) == [
        "01-fase.md:5: fence without a source: use productdoc.sh snippet or mark it proposto",
        f"README.md:3: [[{sha}:src/a.py]]: line 9 is past the end of src/a.py (3 lines) at {sha}",
    ]


def test_a_document_without_readme_is_a_problem(repo: Path) -> None:
    doc = write_doc(repo, {"01-fase.md": "# Fase 1: X\n\nPlanejada.\n"})

    assert rendered(check_pages(doc, repo)) == ["README.md:0: README.md is missing"]


def test_a_flow_without_previews_setup_is_a_problem(repo: Path) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n" + FLOW})

    assert rendered(check_pages(doc, repo)) == ["README.md:3: run productdoc.sh setup"]


def test_a_flow_with_previews_setup_above_the_document_has_no_problem(repo: Path) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n" + FLOW})
    (doc.parent / ".product-doc").mkdir()
    (doc.parent / ".product-doc" / "previews.json").write_text("{}")

    assert check_pages(doc, repo) == []


def run_main(doc: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], validate_error: str | None) -> tuple[int, str]:
    """Runs check's main with validate replaced, and returns the exit code and stdout."""
    monkeypatch.setattr(productdoc_check, "validate", lambda _doc: validate_error)
    code = productdoc_check.main([str(doc)])
    return code, capsys.readouterr().out


def test_main_prints_a_summary_when_nothing_is_wrong(repo: Path, commit: Commit, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sha = commit({"src/a.py": SOURCE})
    doc = write_doc(repo, {"README.md": f"# T\n\n```python [src/a.py em {sha}, linhas 1 a 2]\na = 1\nb = 2\n```\n\n- [[{sha}:src/a.py#L1-L2]]\n", "01-fase.md": "# Fase 1: X\n\nPlanejada.\n\n```sh\nmake test\n```\n"})
    monkeypatch.chdir(repo)

    assert run_main(doc, monkeypatch, capsys, None) == (0, "ok: 2 pages, 1 fences, 1 links, 0 states\n")


def test_main_prints_each_problem_and_exits_one(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n```html\nx\n```\n"})
    monkeypatch.chdir(repo)

    assert run_main(doc, monkeypatch, capsys, None) == (1, "README.md:3: html blocks are not allowed\n")


def test_a_validate_failure_stops_before_the_content_check(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n```html\nx\n```\n"})
    monkeypatch.chdir(repo)

    assert run_main(doc, monkeypatch, capsys, "message: README.md: bad fence") == (1, "message: README.md: bad fence\n")


def test_root_option_sets_the_repository(repo: Path, commit: Commit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sha = commit({"src/a.py": SOURCE})
    doc = write_doc(tmp_path / "elsewhere", {"README.md": f"# T\n\n[[{sha}:src/a.py#L1]]\n"})
    monkeypatch.setattr(productdoc_check, "validate", lambda _doc: None)
    monkeypatch.chdir(tmp_path)

    code = productdoc_check.main([str(doc), "--root", str(repo)])

    assert (code, capsys.readouterr().out) == (0, "ok: 1 pages, 0 fences, 1 links, 0 states\n")


@pytest.mark.parametrize("argv", [[], ["a", "b"], ["a", "--root"]])
def test_wrong_arguments_exit_two(argv: list[str]) -> None:
    assert productdoc_check.main(argv) == 2


def test_validate_reports_the_wrapper_output_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = tmp_path / "productdoc.sh"
    fake.write_text('#!/usr/bin/env bash\nif [ "$2" = bad ]; then echo "message: broken"; exit 1; fi\necho "valid: true"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(productdoc_check, "WRAPPER", fake)

    assert (productdoc_check.validate(Path("good")), productdoc_check.validate(Path("bad"))) == (None, "message: broken")


def test_main_runs_the_flow_states_in_the_browser(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n" + FLOW})
    (doc.parent / ".product-doc").mkdir()
    (doc.parent / ".product-doc" / "previews.json").write_text("{}")
    monkeypatch.setattr(productdoc_check, "browser_check", lambda _doc, _root, states: [productdoc_check.Problem("README.md", 6, f"{states[-1]} did not reach its text")])
    monkeypatch.chdir(repo)

    assert run_main(doc, monkeypatch, capsys, None) == (1, "README.md:6: CreateFailed did not reach its text\n")


def test_main_counts_the_states_that_passed(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    doc = write_doc(repo, {"README.md": "# T\n\n" + FLOW})
    (doc.parent / ".product-doc").mkdir()
    (doc.parent / ".product-doc" / "previews.json").write_text("{}")
    monkeypatch.setattr(productdoc_check, "browser_check", lambda _doc, _root, _states: [])
    monkeypatch.chdir(repo)

    assert run_main(doc, monkeypatch, capsys, None) == (0, "ok: 1 pages, 0 fences, 0 links, 4 states\n")


def test_main_deletes_the_build_caches_of_finished_builds(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    doc = write_doc(repo, {"README.md": "# T\n"})
    caches = doc.parent / ".product-doc" / ".vite"
    for name in ["product-doc-previews-done", "product-doc-previews-live", "out"]:
        (caches / name).mkdir(parents=True)
    temp = tmp_path / "temp"
    (temp / "product-doc-previews-live").mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.chdir(repo)

    run_main(doc, monkeypatch, capsys, None)

    assert sorted(path.name for path in caches.iterdir()) == ["out", "product-doc-previews-live"]
