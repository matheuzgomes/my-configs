"""What a destructive command would lose, measured with read-only git commands."""

import glob
import os
import subprocess
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath
from typing import TypeAlias

from guardlib import paths
from guardlib.rules import Finding
from guardlib.secrets import is_secret_path

UNKNOWN: str = "unknown"
LIMIT: int = 6
Handler: TypeAlias = Callable[[Finding], tuple[str, ...]]


def _git(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, timeout=5, check=False
    )


def _lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    result.check_returncode()
    return [line for line in result.stdout.splitlines() if line]


def _status_path(line: str) -> str:
    return line[3:]


def _is_expansion(target: str) -> bool:
    return "$" in target or "`" in target


def _directory(path: str) -> str:
    current = path
    while not os.path.isdir(current):
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return current


def _toplevel(path: str) -> str | None:
    result = _git(["-C", _directory(path), "rev-parse", "--show-toplevel"])
    return result.stdout.strip() if result.returncode == 0 else None


def _dirty(top: str, path: str) -> tuple[str, ...]:
    result = _git(
        ["-C", top, "status", "--porcelain", "--untracked-files=all", "--", f":(literal){path}"]
    )
    return tuple(_status_path(line) for line in _lines(result))


def _ignored_secrets(top: str, path: str) -> tuple[str, ...]:
    result = _git(
        ["-C", top, "ls-files", "--others", "--ignored", "--exclude-standard", "--", f":(literal){path}"]
    )
    return tuple(line for line in _lines(result) if is_secret_path(line))


def _path_loss(path: str) -> tuple[str, ...]:
    if paths.is_temp(path) or paths.is_disposable(path):
        return ()
    if ".git" in PurePosixPath(path).parts:
        return (path,)
    top = _toplevel(path)
    if top is None:
        return (path,)
    return _dirty(top, path) + _ignored_secrets(top, path)


def _expand(target: str, cwd: str) -> tuple[str, ...]:
    matches = glob.glob(target, root_dir=cwd) or [target]
    return tuple(os.path.normpath(os.path.join(cwd, match)) for match in matches)


def _remove(finding: Finding) -> tuple[str, ...]:
    if not finding.targets:
        return (UNKNOWN,)
    expansions = [target for target in finding.targets if _is_expansion(target)]
    if expansions:
        return (expansions[0],)
    if not finding.cwd and any(not target.startswith("/") for target in finding.targets):
        return (UNKNOWN,)
    absolute = tuple(
        path for target in finding.targets for path in _expand(target, finding.cwd)
    )
    return tuple(loss for path in absolute for loss in _path_loss(path))


def _reset(finding: Finding) -> tuple[str, ...]:
    if paths.is_temp(finding.cwd):
        return ()
    result =_git(["-C", finding.cwd, "status", "--porcelain", "--untracked-files=no"])
    return tuple(_status_path(line) for line in _lines(result))


def _without_force(arg: str) -> str | None:
    if arg in ("-f", "--force"):
        return None
    if arg.startswith("-") and not arg.startswith("--"):
        letters = arg[1:].replace("f", "")
        return f"-{letters}" if letters else None
    return arg


def _clean(finding: Finding) -> tuple[str, ...]:
    if paths.is_temp(finding.cwd):
        return ()
    kept =[arg for arg in map(_without_force, finding.targets) if arg is not None]
    result = _git(["-C", finding.cwd, "clean", "-n", *kept])
    return tuple(
        line.removeprefix("Would remove ")
        for line in _lines(result)
        if line.startswith("Would remove ")
    )


def _default_branches(cwd: str) -> frozenset[str]:
    result = _git(["-C", cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
    name = result.stdout.strip()
    if result.returncode != 0 or not name:
        return frozenset({"main", "master"})
    return frozenset({name.removeprefix("origin/")})


def _pushed_branch(targets: tuple[str, ...], cwd: str) -> str:
    operands = targets[targets.index("origin") + 1 :] if "origin" in targets else targets
    if not operands:
        return _git(["-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    ref = operands[-1]
    destination = ref.split(":")[-1] or ref.split(":")[0]
    return destination.removeprefix("refs/heads/")


def _push_lease(finding: Finding) -> tuple[str, ...]:
    if "origin" not in _git(["-C", finding.cwd, "remote"]).stdout.split():
        return ("no origin",)
    branch = _pushed_branch(finding.targets, finding.cwd)
    return (branch,) if branch in _default_branches(finding.cwd) else ()


def _unpushed(branch: str, cwd: str) -> bool:
    return not _git(["-C", cwd, "branch", "-r", "--contains", branch]).stdout.strip()


def _branch_delete(finding: Finding) -> tuple[str, ...]:
    return tuple(branch for branch in finding.targets if _unpushed(branch, finding.cwd))


FIXED_LOSSES: dict[str, str] = {"push-force": "remote history"}


def _opaque(finding: Finding) -> tuple[str, ...]:
    return (FIXED_LOSSES.get(finding.operation, finding.detail),)


_HANDLERS: dict[str, Handler] = {
    "rm": _remove,
    "find-delete": _remove,
    "reset-hard": _reset,
    "checkout-tree": _reset,
    "restore-tree": _reset,
    "clean": _clean,
    "push-lease": _push_lease,
    "branch-delete": _branch_delete,
}


def lost(finding: Finding) -> tuple[str, ...]:
    """What the finding would lose, at most LIMIT entries with the last saying how many more: empty means nothing, UNKNOWN when git cannot tell."""
    try:
        handler = _HANDLERS.get(finding.operation, _opaque)
        entries: tuple[str, ...] = handler(finding)
        if len(entries) <= LIMIT:
            return entries
        hidden: int = len(entries) - (LIMIT - 1)
        return (*entries[: LIMIT - 1], f"{hidden} more")
    except (OSError, subprocess.SubprocessError):
        return (UNKNOWN,)
