"""productdoc.sh setup builds .scratch/productdoc/.product-doc/ for a React repository from the harness templates."""

import json
import re
from pathlib import Path

import pytest
from conftest import git

import productdoc_setup
from productdoc_cache import CacheError
from productdoc_setup import SetupError, Stack, detect, exclude, local_defaults, render, write_files

LINK = '<link\n          rel="stylesheet"\n          href="https://cdn.example.com/webfont/stylesheet.css"\n        />'


def write(root: Path, files: dict[str, str]) -> Path:
    """Writes the files under root and returns root."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def package(*names: str, tailwind: str | None = None) -> str:
    """A package.json depending on the names, and on tailwindcss at that version."""
    dependencies = dict.fromkeys(names, "1.0.0")
    dev = {"tailwindcss": tailwind} if tailwind else {}
    return json.dumps({"dependencies": dependencies, "devDependencies": dev})


def test_a_next_app_router_repo(tmp_path: Path) -> None:
    root = write(
        tmp_path,
        {
            "package.json": package("react", "next", "jotai", "@tanstack/react-query", "sonner", "next-client-cookies", tailwind="^3.4.1"),
            "app/layout.tsx": f"import './globals.css'\nimport Header from './Header'\nexport default function Layout() {{\n  return <html><head>{LINK}<link href=\"https://x.example\" rel=\"preconnect\" /></head></html>\n}}\n",
            "tailwind.config.ts": "export default {}\n",
        },
    )

    assert detect(root) == Stack(
        framework="next",
        css=["app/globals.css"],
        tailwind="3",
        tailwind_config="tailwind.config.ts",
        providers=["jotai", "react-query", "sonner"],
        stylesheets=["https://cdn.example.com/webfont/stylesheet.css"],
        next_cookies=True,
    )


def test_a_next_layout_under_src_with_an_alias_import(tmp_path: Path) -> None:
    root = write(tmp_path, {"package.json": package("react", "next"), "src/app/layout.tsx": "import '@/styles/globals.css'\n", "src/styles/globals.css": ""})

    assert (detect(root).css, detect(root).tailwind) == (["src/styles/globals.css"], None)


def test_a_pages_router_reads_styles_from_app_and_links_from_document(tmp_path: Path) -> None:
    root = write(
        tmp_path,
        {
            "package.json": package("react", "next"),
            "pages/_app.tsx": "import '../styles/globals.css'\n",
            "pages/_document.tsx": f"export default function D() {{ return <Head>{LINK}</Head> }}\n",
        },
    )

    assert (detect(root).css, detect(root).stylesheets) == (["styles/globals.css"], ["https://cdn.example.com/webfont/stylesheet.css"])


@pytest.mark.parametrize(
    ("href", "url"),
    [
        ("{`https://icons.example.com/style.css?version=${version}`}", "https://icons.example.com/style.css"),
        ("{`https://icons.example.com/style.css?a=1&v=${v}`}", "https://icons.example.com/style.css?a=1"),
        ("{`https://${host}/style.css`}", None),
    ],
)
def test_a_template_literal_href_keeps_its_static_url(tmp_path: Path, href: str, url: str | None) -> None:
    root = write(tmp_path, {"package.json": package("react", "next"), "app/layout.tsx": f'<link\n  rel="stylesheet"\n  href={href}\n/>\n'})

    assert detect(root).stylesheets == ([url] if url else [])


def test_a_vite_repo_with_tailwind_four(tmp_path: Path) -> None:
    root = write(
        tmp_path,
        {
            "package.json": package("react", "vite", tailwind="4.3.3"),
            "src/main.tsx": "import './index.css'\nimport App from './App'\n",
            "index.html": '<html><head><link rel="stylesheet" href="https://fonts.example.com/css2?family=Inter&display=swap"></head></html>\n',
        },
    )

    assert detect(root) == Stack(
        framework="vite",
        css=["src/index.css"],
        tailwind="4",
        tailwind_config=None,
        providers=[],
        stylesheets=["https://fonts.example.com/css2?family=Inter&display=swap"],
        next_cookies=False,
    )


def test_next_and_vite_together_is_next(tmp_path: Path) -> None:
    root = write(tmp_path, {"package.json": package("react", "next", "vite"), "app/layout.tsx": ""})

    assert detect(root).framework == "next"


def test_a_repo_without_react_is_refused(tmp_path: Path) -> None:
    root = write(tmp_path, {"package.json": package("express")})

    with pytest.raises(SetupError, match="^not a React repository$"):
        detect(root)


def test_a_folder_without_package_json_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match=f"^no package.json in {re.escape(str(tmp_path))}$"):
        detect(tmp_path)


TEMPLATES = {
    "common/vite.config.mjs": "export default {}\n",
    "common/previews.tsx": "{{CSS_IMPORTS}}\nimport { decorators } from './decorators'\n",
    "common/previews.html": "<head>\n{{STYLESHEETS}}\n</head>\n",
    "common/decorators.tsx": "start\n// productdoc:if jotai\njotai provider\n// productdoc:end jotai\n// productdoc:if react-query\nquery provider\n// productdoc:end react-query\nend\n",
    "next/stubs/next-link.tsx": "link\n// productdoc:if next-client-cookies\ncookies\n// productdoc:end next-client-cookies\n",
    "local/providers.tsx": "export const Providers = []\n",
}
STACK = Stack(framework="next", css=["app/globals.css"], tailwind="3", tailwind_config="tailwind.config.ts", providers=["jotai"], stylesheets=[], next_cookies=False)


@pytest.fixture
def templates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small template folder in place of the real one."""
    folder = write(tmp_path / "template", TEMPLATES)
    monkeypatch.setattr(productdoc_setup, "TEMPLATE_DIR", folder)
    return folder


@pytest.mark.usefixtures("templates")
def test_render_keeps_the_blocks_of_the_stack_and_drops_the_others(tmp_path: Path) -> None:
    files = render(STACK, tmp_path / "cache", tmp_path / "repo", ["./vendor/cdn.example.com/a.css"])

    assert (files["decorators.tsx"], files["stubs/next-link.tsx"]) == ("start\njotai provider\nend\n", "link\n")


@pytest.mark.usefixtures("templates")
def test_render_fills_the_css_imports_and_the_stylesheet_links(tmp_path: Path) -> None:
    files = render(STACK, tmp_path / "cache", tmp_path / "repo", ["./vendor/cdn.example.com/a.css"])

    assert files["previews.tsx"] == "import '../../../app/globals.css'\nimport { decorators } from './decorators'\n"
    assert files["previews.html"] == '<head>\n<link rel="stylesheet" href="./vendor/cdn.example.com/a.css" />\n</head>\n'


@pytest.mark.usefixtures("templates")
def test_render_points_the_build_at_the_cache_and_describes_the_stack(tmp_path: Path) -> None:
    files = render(STACK, tmp_path / "cache", tmp_path / "repo", [])

    vite = f"node {tmp_path / 'cache'}/node_modules/vite/bin/vite.js"
    assert json.loads(files["previews.json"]) == {
        "build": f"{vite} build --config .product-doc/vite.config.mjs",
        "watch": f"{vite} build --watch --config .product-doc/vite.config.mjs",
    }
    assert json.loads(files["stack.json"]) == {
        "repo": str(tmp_path / "repo"),
        "cache": str(tmp_path / "cache"),
        "framework": "next",
        "css": ["app/globals.css"],
        "tailwind": "3",
        "tailwindConfig": "tailwind.config.ts",
        "providers": ["jotai"],
        "nextCookies": False,
    }


@pytest.mark.usefixtures("templates")
def test_a_vite_stack_gets_no_next_files(tmp_path: Path) -> None:
    vite = Stack(framework="vite", css=[], tailwind=None, tailwind_config=None, providers=[], stylesheets=[], next_cookies=False)

    assert sorted(render(vite, tmp_path / "cache", tmp_path / "repo", [])) == ["decorators.tsx", "previews.html", "previews.json", "previews.tsx", "stack.json", "vite.config.mjs"]


@pytest.mark.usefixtures("templates")
def test_local_defaults_come_from_the_local_templates() -> None:
    assert local_defaults() == {"local/providers.tsx": "export const Providers = []\n"}


def test_write_files_writes_only_what_changed(tmp_path: Path) -> None:
    first = write_files(tmp_path, {"a.txt": "a", "b/c.txt": "c"})

    second = write_files(tmp_path, {"a.txt": "a", "b/c.txt": "changed"})

    assert (first, second, (tmp_path / "b/c.txt").read_text()) == (["a.txt", "b/c.txt"], ["b/c.txt"], "changed")


def test_exclude_appends_the_scratch_folder_once(repo: Path) -> None:
    first = exclude(repo)
    second = exclude(repo)

    exclude_file = repo / git(repo, "rev-parse", "--git-path", "info/exclude")
    assert (first, second, exclude_file.read_text().splitlines().count(".scratch/")) == (True, False, 1)


@pytest.mark.parametrize(("output", "version"), [("v22.22.0\n", (22, 22)), ("v20.19.1", (20, 19))])
def test_node_version_reads_the_major_and_minor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output: str, version: tuple[int, int]) -> None:
    node = write(tmp_path, {"node": f"#!/usr/bin/env bash\nprintf '{output}'\n"}) / "node"
    node.chmod(0o755)
    monkeypatch.setattr(productdoc_setup, "NODE", str(node))

    assert productdoc_setup.node_version() == version


real_node_version = productdoc_setup.node_version

REPO_FILES = {
    "package.json": package("react", "next", "jotai", tailwind="^3.4.1"),
    "app/layout.tsx": f"import './globals.css'\nexport default function L() {{ return <head>{LINK}</head> }}\n",
    "tailwind.config.ts": "export default {}\n",
}


@pytest.fixture
def setup_repo(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, templates: Path) -> Path:
    """A Next repository, with the cache, the downloads and node replaced."""
    del templates
    write(repo, REPO_FILES)
    (repo / "node_modules" / "react").mkdir(parents=True)
    monkeypatch.setattr(productdoc_setup, "ensure_cache", lambda _lock, _root: tmp_path / "cache")
    monkeypatch.setattr(productdoc_setup, "fetch_url", lambda _url: b"body { color: red; }\n")
    monkeypatch.setattr(productdoc_setup, "node_version", lambda: (22, 22))
    return repo


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Runs setup's main and returns its exit code, stdout and stderr."""
    code = productdoc_setup.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_main_writes_the_previews_folder_and_reports_each_file(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(["--root", str(setup_repo)], capsys)

    target = setup_repo / ".scratch" / "productdoc" / ".product-doc"
    assert code == 0
    assert (target / "previews.json").is_file() and (target / "local" / "providers.tsx").is_file()
    assert "wrote: .product-doc/previews.html" in out.splitlines()
    assert "wrote: .git/info/exclude" in out.splitlines()
    assert any((target / "public" / "vendor" / "cdn.example.com").iterdir())


def test_main_a_second_time_changes_nothing(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(["--root", str(setup_repo)], capsys)
    (setup_repo / ".scratch/productdoc/.product-doc/local/providers.tsx").write_text("mine\n")

    code, out, _ = run(["--root", str(setup_repo)], capsys)

    assert (code, out, (setup_repo / ".scratch/productdoc/.product-doc/local/providers.tsx").read_text()) == (0, "nothing changed\n", "mine\n")


def test_main_refuses_an_old_node(setup_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(productdoc_setup, "node_version", lambda: (20, 19))

    assert run(["--root", str(setup_repo)], capsys) == (1, "", "productdoc.sh setup: needs Node 22.12 or newer, found 20.19\n")


def test_main_reports_a_repo_without_react(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(setup_repo, {"package.json": package("express")})

    assert run(["--root", str(setup_repo)], capsys) == (1, "", "productdoc.sh setup: not a React repository\n")


def test_main_asks_for_the_dependencies_when_react_is_not_installed(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (setup_repo / "node_modules" / "react").rmdir()

    assert run(["--root", str(setup_repo)], capsys) == (1, "", "productdoc.sh setup: the repository's dependencies are not installed: run its install (npm ci, pnpm install or yarn) first\n")


def test_main_reports_a_cache_that_cannot_be_built(setup_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def fail(_lock: Path, _root: Path) -> Path:
        raise CacheError("npm ci failed (exit code 1)")

    monkeypatch.setattr(productdoc_setup, "ensure_cache", fail)

    assert run(["--root", str(setup_repo)], capsys) == (1, "", "productdoc.sh setup: npm ci failed (exit code 1)\n")


def test_main_reports_a_broken_package_json(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (setup_repo / "package.json").write_text("{")

    assert run(["--root", str(setup_repo)], capsys) == (1, "", f"productdoc.sh setup: invalid package.json in {setup_repo}\n")


def test_main_reports_a_missing_node(setup_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(productdoc_setup, "node_version", real_node_version)
    monkeypatch.setattr(productdoc_setup, "NODE", str(tmp_path / "no-node"))

    assert run(["--root", str(setup_repo)], capsys) == (1, "", "productdoc.sh setup: node not found: install Node 22.12 or newer\n")


def test_main_outside_a_repository_asks_for_the_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    assert run([], capsys) == (1, "", "productdoc.sh setup: run inside a git repository or pass --root <folder>\n")


def test_main_refuses_a_root_outside_git_before_writing(setup_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    plain = write(tmp_path / "plain", REPO_FILES)
    (plain / "node_modules" / "react").mkdir(parents=True)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    del setup_repo

    assert (run(["--root", str(plain)], capsys), (plain / ".scratch").exists()) == ((1, "", f"productdoc.sh setup: {plain} is not a git repository\n"), False)


def test_main_reports_a_package_json_that_is_not_an_object(setup_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (setup_repo / "package.json").write_text("[]")

    assert run(["--root", str(setup_repo)], capsys) == (1, "", f"productdoc.sh setup: invalid package.json in {setup_repo}\n")


def test_main_uses_the_repository_of_the_current_folder(setup_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(setup_repo / "app")

    code, _, _ = run([], capsys)

    assert (code, (setup_repo / ".scratch/productdoc/.product-doc/previews.json").is_file()) == (0, True)


@pytest.mark.parametrize("argv", [["--root"], ["x"], ["--root", "a", "b"]])
def test_wrong_arguments_exit_two(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert run(argv, capsys)[0] == 2


def test_the_real_templates_exist() -> None:
    assert sorted(path.name for path in (productdoc_setup.TEMPLATE_DIR / "common").iterdir()) == ["decorators.tsx", "previews.html", "previews.tsx", "scenes.ts", "vite.config.mjs"]
