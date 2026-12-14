"""Builds .scratch/productdoc/.product-doc/ for a React repository from the harness templates, filled in from what the repository declares."""

import html
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from productdoc_cache import CACHE_ENV, DEFAULT_ROOT, LOCK_DIR, CacheError, ensure_cache
from productdoc_fonts import FontError, fetch_url, vendor

TEMPLATE_DIR: Path = Path(__file__).resolve().parent / "productdoc-previews" / "template"
NODE: str = "node"
MIN_NODE: tuple[int, int] = (22, 12)
USAGE: str = "usage: productdoc.sh setup [--root <path>]"
ROOT_ARGV_LENGTH: int = 2
ENTRIES: dict[str, tuple[str, ...]] = {
    "next": ("app/layout.tsx", "src/app/layout.tsx", "pages/_app.tsx"),
    "vite": ("src/main.tsx",),
}
PROVIDERS: tuple[tuple[str, str], ...] = (("jotai", "jotai"), ("@tanstack/react-query", "react-query"), ("sonner", "sonner"))
TAILWIND_CONFIGS: tuple[str, ...] = ("tailwind.config.ts", "tailwind.config.js", "tailwind.config.cjs", "tailwind.config.mjs")
HTTP: tuple[str, str] = ("http://", "https://")
LINK_TAG: re.Pattern[str] = re.compile(r"<link\b[^>]*>")
ATTRIBUTE: re.Pattern[str] = re.compile(r"""([\w-]+)\s*=\s*(?:["']([^"']*)["']|\{`([^`]*)`\})""")
DYNAMIC_TAIL: re.Pattern[str] = re.compile(r"[?&][\w-]*=?$")
CSS_IMPORT: re.Pattern[str] = re.compile(r"""import\s+['"]([^'"]+\.css)['"]""")
IF_MARK: re.Pattern[str] = re.compile(r"productdoc:if (\S+)")
END_MARK: re.Pattern[str] = re.compile(r"productdoc:end (\S+)")


class SetupError(Exception):
    """The repository cannot be set up for productdoc, with the reason in the message."""


@dataclass(frozen=True, slots=True)
class Stack:
    """What the previews need to know about the repository's React stack."""

    framework: str
    css: list[str]
    tailwind: str | None
    tailwind_config: str | None
    providers: list[str]
    stylesheets: list[str]
    next_cookies: bool


def _text(path: Path) -> str:
    """Returns the text of path, or an empty string when the file is missing."""
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def css_path(spec: str, entry: str) -> str:
    """Resolves a CSS import of the entry file to a repo-relative POSIX path."""
    if spec.startswith("@/"):
        return ("src/" if entry.startswith("src/") else "") + spec[2:]
    return os.path.normpath(os.path.join(os.path.dirname(entry), spec))


def _attributes(tag: str) -> dict[str, str]:
    """The attributes of one tag; a template literal keeps its text up to the first ${, minus a dangling query parameter."""
    return {name: quoted or DYNAMIC_TAIL.sub("", literal.split("${")[0]) for name, quoted, literal in ATTRIBUTE.findall(tag)}


def stylesheet_hrefs(text: str) -> list[str]:
    """Returns the http or https stylesheet links of the HTML in text, unescaped."""
    links: list[dict[str, str]] = [_attributes(tag) for tag in LINK_TAG.findall(text)]
    return [html.unescape(link["href"]) for link in links if link.get("rel") == "stylesheet" and link.get("href", "").startswith(HTTP) and urlsplit(link["href"]).hostname]


def manifest_of(root: Path) -> dict[str, dict[str, str]]:
    """Returns the parsed package.json of root, or raises SetupError when it is missing or not valid JSON."""
    package: Path = root / "package.json"
    if not package.is_file():
        raise SetupError(f"no package.json in {root}")
    try:
        manifest: dict[str, dict[str, str]] = json.loads(package.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SetupError(f"invalid package.json in {root}") from exc
    if not isinstance(manifest, dict):
        raise SetupError(f"invalid package.json in {root}")
    return manifest


def detect(root: Path) -> Stack:
    """Reads the repository's package.json and entry file and describes its React stack."""
    manifest = manifest_of(root)
    deps: dict[str, str] = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    if "react" not in deps:
        raise SetupError("not a React repository")
    framework = "next" if "next" in deps else "vite"
    entry = next((name for name in ENTRIES[framework] if (root / name).is_file()), ENTRIES[framework][0])
    text = _text(root / entry)
    extra = _text(root / ("pages/_document.tsx" if framework == "next" else "index.html"))
    return Stack(
        framework=framework,
        css=[css_path(spec, entry) for spec in CSS_IMPORT.findall(text)],
        tailwind=next((char for char in deps.get("tailwindcss", "") if char.isdigit()), None),
        tailwind_config=next((name for name in TAILWIND_CONFIGS if (root / name).is_file()), None),
        providers=[tag for name, tag in PROVIDERS if name in deps],
        stylesheets=stylesheet_hrefs(text) + stylesheet_hrefs(extra),
        next_cookies="next-client-cookies" in deps,
    )


def target_of(repo: Path) -> Path:
    """Returns the .product-doc folder of the repository."""
    return repo / ".scratch" / "productdoc" / ".product-doc"


def read_tree(folder: Path) -> dict[str, str]:
    """Returns every file under folder, keyed by its path below folder."""
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in sorted(folder.rglob("*")) if path.is_file()}


def template_sources(framework: str) -> dict[str, str]:
    """Returns the common templates, plus the Next ones for a Next stack."""
    return {**read_tree(TEMPLATE_DIR / "common"), **(read_tree(TEMPLATE_DIR / "next") if framework == "next" else {})}


def keep_blocks(text: str, tags: set[str]) -> list[str]:
    """Keeps the lines outside productdoc:if blocks and inside the blocks whose tag is active."""
    kept: list[str] = []
    open_tag: str | None = None
    for line in text.splitlines():
        if opened := IF_MARK.search(line):
            open_tag = opened[1]
        elif END_MARK.search(line):
            open_tag = None
        elif open_tag is None or open_tag in tags:
            kept.append(line)
    return kept


def fill(lines: list[str], replacements: dict[str, list[str]]) -> str:
    """Joins the lines, replacing each placeholder line with its expansion."""
    out: list[str] = []
    for line in lines:
        out.extend(replacements.get(line.strip(), [line]))
    return "".join(f"{line}\n" for line in out)


def dump(data: dict[str, object]) -> str:
    """Serialises data as indented JSON ending in a newline."""
    return json.dumps(data, indent=2) + "\n"


def render(stack: Stack, cache: Path, repo: Path, hrefs: list[str]) -> dict[str, str]:
    """Returns the .product-doc files for the stack, keyed by their path inside it."""
    target = target_of(repo)
    tags = {
        stack.framework,
        *stack.providers,
        *(["next-client-cookies"] if stack.next_cookies else []),
        *([f"tailwind{stack.tailwind}"] if stack.tailwind else []),
    }
    replacements = {
        "{{CSS_IMPORTS}}": [f"import '{Path(os.path.relpath(repo / css, target)).as_posix()}'" for css in stack.css],
        "{{STYLESHEETS}}": [f'<link rel="stylesheet" href="{href}" />' for href in hrefs],
    }
    files = {key: fill(keep_blocks(text, tags), replacements) for key, text in template_sources(stack.framework).items()}
    vite = f"node {cache}/node_modules/vite/bin/vite.js"
    files["previews.json"] = dump({"build": f"{vite} build --config .product-doc/vite.config.mjs", "watch": f"{vite} build --watch --config .product-doc/vite.config.mjs"})
    files["stack.json"] = dump(
        {
            "repo": str(repo),
            "cache": str(cache),
            "framework": stack.framework,
            "css": stack.css,
            "tailwind": stack.tailwind,
            "tailwindConfig": stack.tailwind_config,
            "providers": stack.providers,
            "nextCookies": stack.next_cookies,
        }
    )
    return files


def local_defaults() -> dict[str, str]:
    """Returns the local templates, keyed local/<name>, unfiltered."""
    return {f"local/{key}": text for key, text in read_tree(TEMPLATE_DIR / "local").items()}


def write_files(target: Path, files: dict[str, str]) -> list[str]:
    """Writes each file that is missing or differs, and returns the keys written."""
    written: list[str] = []
    for key, text in files.items():
        path = target / key
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(key)
    return written


def git_out(repo: Path, *args: str) -> str:
    """Runs git in repo and returns its stdout without surrounding whitespace."""
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def exclude(repo: Path) -> bool:
    """Adds .scratch/ to the repository's info/exclude once, and reports whether it did."""
    path = repo / git_out(repo, "rev-parse", "--git-path", "info/exclude")
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if ".scratch/" in existing.splitlines():
        return False
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{prefix}.scratch/\n")
    return True


def node_version() -> tuple[int, int]:
    """Returns the major and minor version of the node binary."""
    try:
        out: str = subprocess.run([NODE, "--version"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SetupError(f"node not found: install Node {MIN_NODE[0]}.{MIN_NODE[1]} or newer") from exc
    major, minor = out.strip().removeprefix("v").split(".")[:2]
    return int(major), int(minor)


def require_git(root: Path) -> None:
    """Raises SetupError when root is not inside a git work tree."""
    try:
        git_out(root, "rev-parse", "--git-path", "info/exclude")
    except (subprocess.CalledProcessError, OSError) as exc:
        raise SetupError(f"{root} is not a git repository") from exc


def gather(root: Path) -> tuple[Stack, Path, list[str]]:
    """Checks git and node, reads the stack, makes the cache ready and vendors the stylesheets."""
    require_git(root)
    version = node_version()
    if version < MIN_NODE:
        raise SetupError(f"needs Node {MIN_NODE[0]}.{MIN_NODE[1]} or newer, found {version[0]}.{version[1]}")
    stack = detect(root)
    if not (root / "node_modules" / "react").is_dir():
        raise SetupError("the repository's dependencies are not installed: run its install (npm ci, pnpm install or yarn) first")
    cache = ensure_cache(LOCK_DIR, Path(os.environ.get(CACHE_ENV) or DEFAULT_ROOT))
    hrefs = vendor(stack.stylesheets, target_of(root) / "public", fetch_url)
    return stack, cache, hrefs


def toplevel() -> Path:
    """Returns the root of the git repository the current folder is in, or raises SetupError outside one."""
    try:
        return Path(git_out(Path.cwd(), "rev-parse", "--show-toplevel"))
    except subprocess.CalledProcessError as exc:
        raise SetupError("run inside a git repository or pass --root <folder>") from exc


def main(argv: list[str]) -> int:
    """Runs productdoc setup for the repository and reports each file it wrote."""
    if argv and (len(argv) != ROOT_ARGV_LENGTH or argv[0] != "--root"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        root = Path(argv[1]) if argv else toplevel()
        stack, cache, hrefs = gather(root)
    except (SetupError, FontError, CacheError) as exc:
        print(f"productdoc.sh setup: {exc}", file=sys.stderr)
        return 1
    target = target_of(root)
    missing = {key: text for key, text in local_defaults().items() if not (target / key).exists()}
    written = write_files(target, render(stack, cache, root, hrefs)) + write_files(target, missing)
    lines = [f"wrote: .product-doc/{key}" for key in written]
    if exclude(root):
        lines.append("wrote: .git/info/exclude")
    print("\n".join(lines) or "nothing changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
