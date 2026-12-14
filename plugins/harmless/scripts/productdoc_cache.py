"""Builds the productdoc cache from the committed lock and removes the Google Fonts request from the mermaid renderer.

The cache is named after the sha256 of package-lock.json, so a new lock means a new cache. The install runs in a
partial sibling directory that is renamed into place only when every check passes, so a failed build leaves nothing.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

LOCK_DIR: Path = Path(__file__).resolve().parent / "productdoc-previews"
CACHE_ENV: str = "HARMLESS_PRODUCTDOC_CACHE"
DEFAULT_ROOT: Path = Path.home() / ".cache" / "harmless" / "productdoc"
FONT_IMPORT: re.Pattern[str] = re.compile(r"@import url\('https://fonts\.googleapis\.com/[^']*'\);")
FONT_HOST: str = "fonts.googleapis.com"
RENDERER: str = "beautiful-mermaid/dist/index.js"
SCANNED_DIRS: tuple[str, ...] = ("product-doc", "beautiful-mermaid/dist")
SCANNED_SUFFIXES: tuple[str, ...] = (".js", ".mjs", ".cjs", ".css", ".html")
NPM_ARGS: list[str] = ["npm", "ci", "--ignore-scripts", "--legacy-peer-deps", "--no-audit", "--no-fund"]


class CacheError(Exception):
    """The cache cannot be built, or it would still ask the font host for something."""


def cache_dir(lock_dir: Path, cache_root: Path) -> Path:
    """Returns the cache folder for the lock in lock_dir, named by the lock's digest."""
    digest: str = hashlib.sha256((lock_dir / "package-lock.json").read_bytes()).hexdigest()
    return cache_root / digest[:16]


def npm_ci(target: Path) -> None:
    """Installs the locked packages in target with npm ci, without install scripts or telemetry."""
    env: dict[str, str] = {**os.environ, "DO_NOT_TRACK": "1", "NPM_CONFIG_UPDATE_NOTIFIER": "false"}
    subprocess.run(NPM_ARGS, cwd=target, check=True, env=env, stdout=sys.stderr)


def run_install(partial: Path, install: Callable[[Path], None]) -> None:
    """Runs the install in partial and turns its failures into CacheError."""
    try:
        install(partial)
    except subprocess.CalledProcessError as error:
        raise CacheError(f"npm ci failed (exit code {error.returncode})") from error
    except OSError as error:
        raise CacheError(f"npm ci failed ({error})") from error


def strip_font_imports(partial: Path) -> None:
    """Removes the Google Fonts @import from the mermaid renderer, leaving the rest of its bytes alone."""
    renderer: Path = partial / "node_modules" / RENDERER
    if renderer.is_file():
        text: str = renderer.read_bytes().decode("utf-8")
        renderer.write_bytes(FONT_IMPORT.sub("", text).encode("utf-8"))


def scanned_files(partial: Path) -> list[Path]:
    """Lists the files under the scanned package folders whose suffix can load a font."""
    return [
        path
        for name in SCANNED_DIRS
        for path in (partial / "node_modules" / name).rglob("*")
        if path.is_file() and path.suffix in SCANNED_SUFFIXES
    ]


def refuse_font_requests(partial: Path) -> None:
    """Raises CacheError naming the first scanned file that still mentions the font host."""
    for path in sorted(scanned_files(partial)):
        if FONT_HOST.encode("utf-8") in path.read_bytes():
            raise CacheError(f"{path.relative_to(partial).as_posix()} still requests {FONT_HOST}")


def build(partial: Path, lock_dir: Path, install: Callable[[Path], None]) -> None:
    """Installs the lock into the new partial folder and runs every check on it."""
    partial.mkdir()
    for name in ("package.json", "package-lock.json"):
        shutil.copy2(lock_dir / name, partial / name)
    run_install(partial, install)
    strip_font_imports(partial)
    refuse_font_requests(partial)


def _build_partial(cache_root: Path, partial: Path, lock_dir: Path, install: Callable[[Path], None]) -> None:
    """Creates the cache root and builds the partial folder in it, turning an OSError into CacheError."""
    try:
        cache_root.mkdir(parents=True, exist_ok=True)
        build(partial, lock_dir, install)
    except OSError as error:
        raise CacheError(f"could not build the cache in {cache_root}: {error}") from error


def _publish(partial: Path, final: Path) -> None:
    """Renames the partial folder to the final cache, accepting a rename that lost to a finished run."""
    try:
        partial.rename(final)
    except OSError as error:
        if not final.exists():
            raise CacheError(f"could not move the cache to {final}: {error}") from error


def ensure_cache(lock_dir: Path, cache_root: Path, install: Callable[[Path], None] = npm_ci) -> Path:
    """Returns the cache for the lock, building it first when it does not exist yet."""
    final: Path = cache_dir(lock_dir, cache_root)
    if final.exists():
        return final
    partial: Path = final.with_name(f"{final.name}.partial-{os.getpid()}")
    try:
        _build_partial(cache_root, partial, lock_dir, install)
        _publish(partial, final)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return final


def main(argv: list[str]) -> int:
    """Prints the cache path and returns 0, or reports a CacheError on stderr and returns 1."""
    if argv:
        return 2
    cache_root: Path = Path(os.environ.get(CACHE_ENV) or DEFAULT_ROOT)
    try:
        cache: Path = ensure_cache(LOCK_DIR, cache_root)
    except CacheError as error:
        print(f"productdoc cache: {error}", file=sys.stderr)
        return 1
    print(cache)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
