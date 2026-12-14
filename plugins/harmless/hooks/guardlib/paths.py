"""Temp paths and disposable build outputs, the places the guards let through."""

import os
from pathlib import PurePosixPath

TEMP_ROOTS: tuple[str, ...] = tuple(f"/{name}/" for name in ("tmp", "var/tmp", "private/tmp"))
SCRATCH_MARKER: str = "/scratchpad/"
MKTEMP: str = f"{TEMP_ROOTS[0]}mktemp"
DISPOSABLE: frozenset[str] = frozenset(
    {
        "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis",
        ".coverage", "htmlcov", "dist", "build", "target", ".venv", "venv", ".tox", ".nox", "mutants",
        ".next", ".turbo", "coverage", ".cache", ".eggs", ".dmypy.json", "coverage.xml", "junit.xml",
        ".metrics",
    }
)


def is_temp(path: str) -> bool:
    """True under a temp root (never the root itself), under a scratchpad, or under the mktemp prefix."""
    if path.startswith(MKTEMP) or SCRATCH_MARKER in f"{path}/":
        return True
    absolute: str = os.path.abspath(path) + "/"
    return absolute.startswith(TEMP_ROOTS) and absolute not in TEMP_ROOTS


def is_disposable(path: str) -> bool:
    """True when a path segment is a known build or cache name, an egg-info folder or a virtualenv."""
    return any(
        part in DISPOSABLE or part.endswith(".egg-info") or part.startswith(".venv")
        for part in PurePosixPath(path).parts
    )
