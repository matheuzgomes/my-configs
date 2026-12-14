"""The productdoc cache: the pinned packages installed once, with the Google Fonts import taken out of the mermaid renderer."""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import productdoc_cache
from productdoc_cache import CacheError, cache_dir, ensure_cache

PLUGIN = Path(__file__).resolve().parent.parent
WRAPPER = PLUGIN / "scripts" / "productdoc.sh"
RENDERER = (
    "const a = 1;\n"
    "    `@import url('https://fonts.googleapis.com/css2?family=${encodeURIComponent(font)}:wght@400;500;600;700&amp;display=swap');`,\n"
    "    ...hasMonoFont ? [`@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&amp;display=swap');`] : []\n"
    "const b = 2;\n"
)
CLEAN_RENDERER = "const a = 1;\n    ``,\n    ...hasMonoFont ? [``] : []\nconst b = 2;\n"


@pytest.fixture
def lock_dir(tmp_path: Path) -> Path:
    """A package.json and package-lock.json like the committed ones."""
    folder = tmp_path / "lock"
    folder.mkdir()
    (folder / "package.json").write_text('{"name": "x"}\n')
    (folder / "package-lock.json").write_text('{"lockfileVersion": 3}\n')
    return folder


def fake_install(files: dict[str, str]) -> Callable[[Path], None]:
    """An install that writes the given files under target/node_modules."""

    def install(target: Path) -> None:
        for name, text in files.items():
            path = target / "node_modules" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    return install


def test_the_cache_is_named_after_the_lock(lock_dir: Path, tmp_path: Path) -> None:
    first = cache_dir(lock_dir, tmp_path / "cache")
    (lock_dir / "package-lock.json").write_text('{"lockfileVersion": 3, "x": 1}\n')

    second = cache_dir(lock_dir, tmp_path / "cache")

    assert (first.parent, len(first.name), first.name != second.name) == (tmp_path / "cache", 16, True)


def test_a_missing_cache_is_installed_from_the_lock(lock_dir: Path, tmp_path: Path) -> None:
    seen: list[str] = []

    def install(target: Path) -> None:
        seen.append((target / "package-lock.json").read_text())
        fake_install({"product-doc/bin.js": "run()\n"})(target)

    cache = ensure_cache(lock_dir, tmp_path / "cache", install)

    assert (cache, (cache / "node_modules/product-doc/bin.js").read_text(), seen) == (cache_dir(lock_dir, tmp_path / "cache"), "run()\n", ['{"lockfileVersion": 3}\n'])
    assert sorted(path.name for path in (tmp_path / "cache").iterdir()) == [cache.name]


def test_the_font_import_is_taken_out_of_the_renderer(lock_dir: Path, tmp_path: Path) -> None:
    install = fake_install({"beautiful-mermaid/dist/index.js": RENDERER, "beautiful-mermaid/src/theme.ts": RENDERER, "beautiful-mermaid/dist/index.js.map": RENDERER})

    cache = ensure_cache(lock_dir, tmp_path / "cache", install)

    assert (cache / "node_modules/beautiful-mermaid/dist/index.js").read_text() == CLEAN_RENDERER


@pytest.mark.parametrize("name", ["product-doc/lib/fonts.js", "product-doc/viewer-dist/index.html", "beautiful-mermaid/dist/extra.mjs", "product-doc/viewer-dist/a.css"])
def test_a_remaining_font_request_refuses_the_cache(lock_dir: Path, tmp_path: Path, name: str) -> None:
    install = fake_install({name: "load('https://fonts.googleapis.com/css2?family=X')\n"})

    with pytest.raises(CacheError, match=f"^node_modules/{name} still requests fonts.googleapis.com$"):
        ensure_cache(lock_dir, tmp_path / "cache", install)

    assert list((tmp_path / "cache").iterdir()) == []


def test_a_failed_install_leaves_nothing_behind(lock_dir: Path, tmp_path: Path) -> None:
    def install(target: Path) -> None:
        fake_install({"product-doc/bin.js": "half\n"})(target)
        raise subprocess.CalledProcessError(1, ["npm", "ci"])

    with pytest.raises(CacheError, match="^npm ci failed"):
        ensure_cache(lock_dir, tmp_path / "cache", install)

    assert list((tmp_path / "cache").iterdir()) == []


def test_an_interrupted_install_leaves_nothing_behind(lock_dir: Path, tmp_path: Path) -> None:
    def install(target: Path) -> None:
        fake_install({"product-doc/bin.js": "half\n"})(target)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        ensure_cache(lock_dir, tmp_path / "cache", install)

    assert list((tmp_path / "cache").iterdir()) == []


def test_a_cache_another_run_finished_first_is_used(lock_dir: Path, tmp_path: Path) -> None:
    final = cache_dir(lock_dir, tmp_path / "cache")

    def install(target: Path) -> None:
        fake_install({"product-doc/bin.js": "mine\n"})(target)
        fake_install({"product-doc/bin.js": "theirs\n"})(final)

    assert ensure_cache(lock_dir, tmp_path / "cache", install) == final
    assert ((final / "node_modules/product-doc/bin.js").read_text(), [path.name for path in (tmp_path / "cache").iterdir()]) == ("theirs\n", [final.name])


def test_a_cache_that_cannot_be_moved_into_place_is_refused(lock_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "cache"

    def install(target: Path) -> None:
        fake_install({"product-doc/bin.js": "run()\n"})(target)
        root.chmod(0o555)

    try:
        with pytest.raises(CacheError, match="^could not move the cache to "):
            ensure_cache(lock_dir, root, install)
    finally:
        root.chmod(0o755)


def test_a_cache_root_that_cannot_be_written_is_refused(lock_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "cache"
    root.mkdir()
    root.chmod(0o555)

    try:
        with pytest.raises(CacheError, match="^could not build the cache in "):
            ensure_cache(lock_dir, root, fake_install({"product-doc/bin.js": "run()\n"}))
    finally:
        root.chmod(0o755)


def test_an_existing_cache_installs_nothing(lock_dir: Path, tmp_path: Path) -> None:
    calls: list[Path] = []
    ensure_cache(lock_dir, tmp_path / "cache", fake_install({"product-doc/bin.js": "run()\n"}))

    ensure_cache(lock_dir, tmp_path / "cache", calls.append)

    assert calls == []


def fake_npm(folder: Path, *, fails: bool) -> dict[str, str]:
    """An environment whose npm writes node_modules/product-doc/bin.js in its working folder, or fails."""
    folder.mkdir()
    npm = folder / "npm"
    body = "exit 3" if fails else "echo 'added 1 package'; mkdir -p node_modules/product-doc && echo 'run()' > node_modules/product-doc/bin.js"
    npm.write_text(f"#!/usr/bin/env bash\n{body}\n")
    npm.chmod(0o755)
    return {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"}


def test_npm_ci_runs_npm_in_the_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = fake_npm(tmp_path / "bin", fails=False)
    monkeypatch.setenv("PATH", env["PATH"])
    target = tmp_path / "target"
    target.mkdir()

    productdoc_cache.npm_ci(target)

    assert (target / "node_modules/product-doc/bin.js").read_text() == "run()\n"


def test_main_prints_only_the_cache_path_on_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PATH", fake_npm(tmp_path / "bin", fails=False)["PATH"])
    monkeypatch.setenv("HARMLESS_PRODUCTDOC_CACHE", str(tmp_path / "cache"))

    code = productdoc_cache.main([])

    assert (code, capfd.readouterr().out) == (0, f"{cache_dir(productdoc_cache.LOCK_DIR, tmp_path / 'cache')}\n")


def test_main_reports_a_failed_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PATH", fake_npm(tmp_path / "bin", fails=True)["PATH"])
    monkeypatch.setenv("HARMLESS_PRODUCTDOC_CACHE", str(tmp_path / "cache"))

    code = productdoc_cache.main([])

    assert (code, capsys.readouterr().err.startswith("productdoc cache: npm ci failed")) == (1, True)


def test_the_lock_dir_holds_the_committed_lock() -> None:
    assert sorted(path.name for path in productdoc_cache.LOCK_DIR.glob("package*.json")) == ["package-lock.json", "package.json"]


def wrapper(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Runs productdoc.sh against a prebuilt cache whose productdoc prints its arguments and telemetry switch."""
    cache = cache_dir(productdoc_cache.LOCK_DIR, tmp_path / "cache")
    bin_js = cache / "node_modules/product-doc/bin.js"
    bin_js.parent.mkdir(parents=True)
    bin_js.write_text("console.log(process.argv.slice(2).join(' ') + '|' + process.env.DO_NOT_TRACK + process.env.DIFFMAP_TELEMETRY)\n")
    env = {**os.environ, "HARMLESS_PRODUCTDOC_CACHE": str(tmp_path / "cache")}
    return subprocess.run([str(WRAPPER), *args], capture_output=True, text=True, env=env, check=False)


@pytest.mark.parametrize("verb", ["validate", "serve", "list"])
def test_the_wrapper_runs_productdoc_from_the_cache_with_telemetry_off(tmp_path: Path, verb: str) -> None:
    done = wrapper(tmp_path, verb, "doc")

    assert (done.returncode, done.stdout) == (0, f"{verb} doc|10\n")


def test_the_wrapper_runs_snippet_and_check_in_python(tmp_path: Path) -> None:
    assert (wrapper(tmp_path, "snippet").returncode, wrapper(tmp_path / "b", "check").returncode) == (2, 2)


@pytest.mark.parametrize("verb", ["share", "login", "update", ""])
def test_the_wrapper_refuses_other_verbs(tmp_path: Path, verb: str) -> None:
    done = wrapper(tmp_path, verb)

    assert (done.returncode, done.stderr) == (2, f"productdoc.sh: only validate, serve, list, snippet, check and setup run here, got '{verb}'\n")
