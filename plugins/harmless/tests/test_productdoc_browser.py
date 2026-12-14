"""The browser part of productdoc.sh check: a viewer for the document, then every flow state run in Chromium."""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import productdoc_browser
import productdoc_cache
from productdoc_browser import BrowserError, browser_check, flow_positions, open_viewer, running_viewer, state_problems

FLOW = "# T\n\n```flow [Criando]\nmedia/C.preview.tsx#Empty\n  media/C.preview.tsx#CreateFailed: Clica\n```\n"
FAKE_WRAPPER = """#!/usr/bin/env bash
case "$1" in
  list) printf '%s\\n' "$FAKE_LISTING" ;;
  serve)
    [ -n "${FAKE_SERVE_FAILS:-}" ] && { echo boom; exit 1; }
    while [ "$#" -gt 0 ]; do [ "$1" = --port ] && port="$2"; shift; done
    cd "$(mktemp -d)"
    if [ -z "${FAKE_NO_PREVIEWS:-}" ]; then mkdir -p __diffmap/previews && echo built > __diffmap/previews/previews.html; fi
    exec python3 -m http.server "$port" --bind 127.0.0.1
    ;;
esac
"""


def write_doc(folder: Path) -> Path:
    """A document whose README holds a flow with two states."""
    folder.mkdir(parents=True)
    (folder / "README.md").write_text(FLOW)
    return folder


def listing(*entries: tuple[str, Path]) -> str:
    """The JSON `productdoc.sh list --format json` prints for these viewers."""
    return json.dumps({"instances": [{"pid": 1, "title": "t", "url": url, "file": str(file)} for url, file in entries]})


def responds(url: str) -> bool:
    """Tells whether something answers HTTP at url."""
    try:
        with urllib.request.urlopen(url, timeout=1):
            return True
    except (urllib.error.URLError, ConnectionError):
        return False


@pytest.fixture
def fake_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Replaces productdoc.sh by a script whose list prints FAKE_LISTING and whose serve runs a static server."""
    script = tmp_path / "productdoc.sh"
    script.write_text(FAKE_WRAPPER)
    script.chmod(0o755)
    monkeypatch.setattr(productdoc_browser, "WRAPPER", script)
    monkeypatch.setattr(productdoc_browser, "START_SECONDS", 5.0)
    monkeypatch.setenv("FAKE_LISTING", listing())


def test_running_viewer_finds_the_url_serving_the_document(tmp_path: Path) -> None:
    doc = tmp_path / "doc"

    assert running_viewer(doc, listing(("http://127.0.0.1:1", tmp_path / "other"), ("http://127.0.0.1:2", doc))) == "http://127.0.0.1:2"


@pytest.mark.parametrize("text", ["", "not json", '{"instances": 3}', '{"instances": [{"url": 1}]}', "[]"])
def test_running_viewer_reads_anything_else_as_no_viewer(tmp_path: Path, text: str) -> None:
    assert running_viewer(tmp_path, text) is None


def test_flow_positions_give_each_state_its_page_and_line(tmp_path: Path) -> None:
    doc = write_doc(tmp_path / "doc")

    assert flow_positions(doc) == {"Empty": ("README.md", 4), "CreateFailed": ("README.md", 5)}


def test_state_problems_turn_failed_states_and_their_findings_into_problems() -> None:
    output = "\n".join(
        [
            json.dumps({"state": "Empty", "ok": True, "ms": 50, "text": "", "problems": []}),
            "a line that is not json",
            json.dumps({"state": "CreateFailed", "ok": False, "ms": 15000, "text": "Crie a sua senha", "problems": ["external request: https://x.example/a"]}),
        ]
    )

    problems = state_problems(output, {"Empty": ("README.md", 4), "CreateFailed": ("README.md", 5)})

    assert [str(problem) for problem in problems] == [
        'README.md:5: CreateFailed did not reach its text in 15 s: "Crie a sua senha"',
        "README.md:5: CreateFailed: external request: https://x.example/a",
    ]


def test_a_state_missing_from_the_flow_is_placed_on_the_readme() -> None:
    output = json.dumps({"state": "Other", "ok": False, "ms": 1, "text": "x" * 300, "problems": []})

    assert [str(problem) for problem in state_problems(output, {})] == [f'README.md:0: Other did not reach its text in 15 s: "{"x" * 200}"']


@pytest.mark.usefixtures("fake_wrapper")
def test_a_running_viewer_is_reused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv("FAKE_LISTING", listing(("http://127.0.0.1:9", doc)))

    with open_viewer(doc, tmp_path) as url:
        assert url == "http://127.0.0.1:9"


@pytest.mark.usefixtures("fake_wrapper")
def test_without_a_viewer_one_is_started_and_stopped(tmp_path: Path) -> None:
    doc = write_doc(tmp_path / "doc")

    with open_viewer(doc, tmp_path) as url:
        assert responds(url)

    assert not responds(url)


@pytest.mark.usefixtures("fake_wrapper")
def test_a_viewer_that_does_not_start_is_reported_with_its_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv("FAKE_SERVE_FAILS", "1")

    with pytest.raises(BrowserError) as raised, open_viewer(doc, tmp_path):
        pass

    assert str(raised.value) == "the viewer did not start:\nboom"


@pytest.mark.usefixtures("fake_wrapper")
def test_a_viewer_whose_previews_are_not_built_yet_is_not_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv("FAKE_NO_PREVIEWS", "1")
    monkeypatch.setattr(productdoc_browser, "START_SECONDS", 1.5)

    with pytest.raises(BrowserError) as raised, open_viewer(doc, tmp_path):
        pass

    assert str(raised.value).startswith("the viewer did not start:")


FAKE_NODE = """#!/usr/bin/env bash
case "$1" in
  *cli.js) touch "$FAKE_MARKER" ;;
  *check.mjs)
    if [ -n "${FAKE_NO_CHROMIUM:-}" ] && [ ! -e "$FAKE_MARKER" ]; then exit 2; fi
    if [ -n "${FAKE_NEVER_CHROMIUM:-}" ]; then exit 2; fi
    [ -d "$3" ] || exit 9
    if [ -n "${FAKE_CRASH:-}" ]; then echo 'starting' >&2; echo 'Error: boom' >&2; exit 1; fi
    echo '{"state": "Empty", "ok": true, "ms": 40, "text": "", "problems": []}'
    echo '{"state": "CreateFailed", "ok": false, "ms": 15000, "text": "tela", "problems": []}'
    exit 1
    ;;
esac
"""


@pytest.fixture
def fake_node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_wrapper: None) -> None:
    """Replaces node by a script that plays check.mjs and the Playwright installer, over a prebuilt cache."""
    del fake_wrapper
    script = tmp_path / "node"
    script.write_text(FAKE_NODE)
    script.chmod(0o755)
    monkeypatch.setattr(productdoc_browser, "NODE", str(script))
    monkeypatch.setenv("FAKE_MARKER", str(tmp_path / "chromium-installed"))
    monkeypatch.setenv("HARMLESS_PRODUCTDOC_CACHE", str(tmp_path / "cache"))
    productdoc_cache.cache_dir(productdoc_cache.LOCK_DIR, tmp_path / "cache").mkdir(parents=True)


@pytest.mark.usefixtures("fake_node")
def test_browser_check_reports_the_states_that_failed(tmp_path: Path) -> None:
    doc = write_doc(tmp_path / "doc")

    problems = browser_check(doc, tmp_path, ["Empty", "CreateFailed"])

    assert ([str(problem) for problem in problems], (doc / ".check").is_dir()) == (['README.md:5: CreateFailed did not reach its text in 15 s: "tela"'], True)


@pytest.mark.usefixtures("fake_node")
@pytest.mark.parametrize(
    ("variable", "expected"),
    [
        ("FAKE_NO_CHROMIUM", 'README.md:5: CreateFailed did not reach its text in 15 s: "tela"'),
        ("FAKE_NEVER_CHROMIUM", "README.md:0: Chromium does not open: run sudo npx playwright@1.65.2 install-deps chromium"),
    ],
)
def test_a_missing_chromium_is_installed_once_before_the_check_gives_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str, expected: str) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv(variable, "1")

    problems = browser_check(doc, tmp_path, ["CreateFailed"])

    assert [str(problem) for problem in problems] == [expected]


@pytest.mark.usefixtures("fake_node")
def test_a_state_the_check_never_reported_is_a_problem(tmp_path: Path) -> None:
    doc = write_doc(tmp_path / "doc")

    problems = browser_check(doc, tmp_path, ["Empty", "WeakPassword"])

    assert [str(problem) for problem in problems] == ['README.md:5: CreateFailed did not reach its text in 15 s: "tela"', "README.md:0: WeakPassword did not run: the check gave no result for it"]


@pytest.mark.usefixtures("fake_node")
def test_a_check_that_crashes_reports_every_state_with_its_last_error_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv("FAKE_CRASH", "1")

    problems = browser_check(doc, tmp_path, ["Empty", "CreateFailed"])

    assert [str(problem) for problem in problems] == ["README.md:4: Empty did not run: Error: boom", "README.md:5: CreateFailed did not run: Error: boom"]


@pytest.mark.usefixtures("fake_node")
def test_a_viewer_that_does_not_start_is_a_problem_of_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = write_doc(tmp_path / "doc")
    monkeypatch.setenv("FAKE_SERVE_FAILS", "1")

    assert [str(problem) for problem in browser_check(doc, tmp_path, ["Empty"])] == ["README.md:0: the viewer did not start:\nboom"]


@pytest.mark.usefixtures("fake_node")
def test_a_missing_node_is_a_problem_of_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(productdoc_browser, "NODE", str(tmp_path / "no-node"))

    assert [str(problem) for problem in browser_check(write_doc(tmp_path / "doc"), tmp_path, ["Empty"])] == ["README.md:0: node not found: install Node 22.12 or newer"]


def test_a_cache_that_cannot_be_built_is_a_problem_of_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_lock: Path, _root: Path) -> Path:
        raise productdoc_cache.CacheError("npm ci failed (exit code 1)")

    monkeypatch.setattr(productdoc_browser, "ensure_cache", fail)

    assert [str(problem) for problem in browser_check(write_doc(tmp_path / "doc"), tmp_path, ["Empty"])] == ["README.md:0: npm ci failed (exit code 1)"]


def test_the_check_script_ships_beside_the_lock() -> None:
    assert (productdoc_browser.CHECK_SCRIPT.parent, productdoc_browser.CHECK_SCRIPT.name) == (productdoc_cache.LOCK_DIR, "check.mjs")


def test_node_is_found_on_path() -> None:
    assert any((Path(folder) / productdoc_browser.NODE).exists() for folder in os.environ["PATH"].split(os.pathsep))
