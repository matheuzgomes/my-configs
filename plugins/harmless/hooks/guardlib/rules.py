"""Classify one simple shell command as destructive, a secret read, a secret write or a secret commit."""

import itertools
import posixpath
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from guardlib.secrets import is_secret_path, mentions_secret_path
from guardlib.shell import Command

Kind = Literal["destructive", "secret-read", "secret-write", "secret-commit"]
Operation = Literal[
    "rm",
    "find-delete",
    "reset-hard",
    "checkout-tree",
    "restore-tree",
    "clean",
    "push-force",
    "push-lease",
    "branch-delete",
    "stash-drop",
    "device",
    "secret-path",
    "git-add-secret",
    "commit",
    "unparsed",
]
Decision = Literal["ask", "deny"]


@dataclass(frozen=True)
class Finding:
    """One risky behaviour found in a command, described without any file contents."""

    kind: Kind
    operation: Operation
    targets: tuple[str, ...]
    cwd: str
    detail: str


@dataclass(frozen=True)
class Answer:
    """The decision a hook reports to the agent, with the reason shown to the developer."""

    decision: Decision
    reason: str


GitRule = Callable[[Sequence[str], str], Finding | None]

METADATA: frozenset[str] = frozenset(
    {
        "ls",
        "for",
        "stat",
        "test",
        "[",
        "[[",
        "file",
        "touch",
        "chmod",
        "chown",
        "du",
        "realpath",
        "dirname",
        "basename",
        "mkdir",
        "wc",
        "echo",
        "printf",
        "find",
        "fd",
        "readlink",
    }
)
PATTERN_FIRST: frozenset[str] = frozenset(
    {"grep", "egrep", "fgrep", "rg", "sed", "awk", "gawk", "jq", "yq", "perl"}
)
PATTERN_FLAGS: frozenset[str] = frozenset({"-e", "-f", "--regexp", "--file"})
RECURSIVE_FLAGS: frozenset[str] = frozenset({"-r", "-R", "--recursive"})
RM_NAMES: frozenset[str] = frozenset({"rm", "/bin/rm"})
GIT_VALUE_OPTIONS: frozenset[str] = frozenset({"-c", "--git-dir", "--work-tree", "-C"})
PUSH_FORCE_FLAGS: frozenset[str] = frozenset({"-f", "--force", "--mirror", "-d", "--delete"})
CHECKOUT_FORCE_FLAGS: frozenset[str] = frozenset({"-f", "--force"})
TREE_OPERANDS: frozenset[str] = frozenset({".", ":/"})
CLEAN_FORCE_FLAGS: frozenset[str] = frozenset({"-f", "--force"})
CLEAN_DRY_FLAGS: frozenset[str] = frozenset({"-n", "--dry-run"})
COMMIT_ALL_FLAGS: frozenset[str] = frozenset({"-a", "--all"})
SECRET_OPTIONS: dict[str, Callable[[str], bool]] = {
    "--include": mentions_secret_path,
    "--env-file": is_secret_path,
}


def _name(argv: Sequence[str]) -> str:
    return argv[0] if argv else ""


def _flags(args: Sequence[str]) -> frozenset[str]:
    found: set[str] = set()
    for arg in args:
        if arg == "--":
            break
        if arg.startswith("--"):
            found.add(arg.partition("=")[0])
        elif arg.startswith("-") and len(arg) > 1:
            found.update("-" + letter for letter in arg[1:])
    return frozenset(found)


def _operands(args: Sequence[str]) -> tuple[str, ...]:
    found: list[str] = []
    after_separator = False
    for arg in args:
        if after_separator or (arg != "--" and not arg.startswith("-")):
            found.append(arg)
        elif arg == "--":
            after_separator = True
    return tuple(found)


def _roots(args: Sequence[str]) -> tuple[str, ...]:
    roots: list[str] = []
    for arg in args:
        if arg.startswith(("-", "(", "!", "\\(")):
            break
        roots.append(arg)
    return tuple(roots)


def _execs_rm(args: Sequence[str]) -> bool:
    return any(
        arg in ("-exec", "-execdir") and following in RM_NAMES
        for arg, following in itertools.pairwise(args)
    )


def _redirect_finding(command: Command) -> Finding | None:
    for operator, target in command.redirects:
        if is_secret_path(target):
            kind: Kind = "secret-write" if ">" in operator else "secret-read"
            return Finding(
                kind,
                "secret-path",
                (target,),
                command.cwd,
                f"redirect {operator} {target}",
            )
    return None


def _device_finding(command: Command) -> Finding | None:
    name = _name(command.argv)
    writes_device = name == "dd" and any(
        arg.startswith("of=/dev/") for arg in command.argv[1:]
    )
    if writes_device or name.startswith("mkfs"):
        return Finding("destructive", "device", (), command.cwd, f"{name} writes a device")
    return None


def _rm_finding(command: Command) -> Finding | None:
    args = command.argv[1:]
    if _name(command.argv) != "rm" or not (_flags(args) & RECURSIVE_FLAGS):
        return None
    targets = _operands(args)
    return Finding(
        "destructive", "rm", targets, command.cwd, " ".join(("rm -r",) + targets)
    )


def _find_finding(command: Command) -> Finding | None:
    args = command.argv[1:]
    if _name(command.argv) != "find":
        return None
    if "-delete" not in args and not _execs_rm(args):
        return None
    roots = _roots(args)
    return Finding(
        "destructive",
        "find-delete",
        roots,
        command.cwd,
        " ".join(("find",) + roots + ("-delete",)),
    )


def _git_globals(command: Command) -> tuple[str, int]:
    cwd = command.cwd
    index = 1
    while index < len(command.argv) and command.argv[index].startswith("-"):
        if command.argv[index] == "-C" and index + 1 < len(command.argv):
            cwd = posixpath.normpath(posixpath.join(cwd, command.argv[index + 1]))
        index += 2 if command.argv[index] in GIT_VALUE_OPTIONS else 1
    return cwd, index


def _push_rule(args: Sequence[str], cwd: str) -> Finding | None:
    targets = _operands(args)
    if any(arg.startswith("--force-with-lease") for arg in args):
        return Finding("destructive", "push-lease", targets, cwd, "git push --force-with-lease")
    forced: bool = bool(_flags(args) & PUSH_FORCE_FLAGS) or any(
        target.startswith(("+", ":")) for target in targets
    )
    if forced:
        return Finding("destructive", "push-force", targets, cwd, "git push --force")
    return None


def _reset_rule(args: Sequence[str], cwd: str) -> Finding | None:
    if "--hard" not in args:
        return None
    return Finding("destructive", "reset-hard", (), cwd, "git reset --hard")


def _checkout_rule(args: Sequence[str], cwd: str) -> Finding | None:
    targets = _operands(args)
    if bool(_flags(args) & CHECKOUT_FORCE_FLAGS) or "." in targets:
        return Finding(
            "destructive", "checkout-tree", (), cwd, "git checkout over the whole tree"
        )
    return None


def _restore_rule(args: Sequence[str], cwd: str) -> Finding | None:
    flags = _flags(args)
    if not TREE_OPERANDS.intersection(_operands(args)):
        return None
    if (flags & {"--staged", "-S"}) and not (flags & {"--worktree", "-W"}):
        return None
    return Finding(
        "destructive", "restore-tree", (), cwd, "git restore over the whole tree"
    )


def _clean_rule(args: Sequence[str], cwd: str) -> Finding | None:
    flags = _flags(args)
    if not (flags & CLEAN_FORCE_FLAGS) or (flags & CLEAN_DRY_FLAGS):
        return None
    targets = tuple(args)
    return Finding("destructive", "clean", targets, cwd, " ".join(("git clean",) + targets))


def _branch_rule(args: Sequence[str], cwd: str) -> Finding | None:
    flags = _flags(args)
    deletes_forced: bool = bool(flags & {"-d", "--delete"}) and bool(
        flags & {"-f", "--force"}
    )
    if "-D" not in flags and not deletes_forced:
        return None
    targets = _operands(args)
    return Finding(
        "destructive", "branch-delete", targets, cwd, " ".join(("git branch -D",) + targets)
    )


def _stash_rule(args: Sequence[str], cwd: str) -> Finding | None:
    if not args or args[0] not in ("drop", "clear"):
        return None
    return Finding("destructive", "stash-drop", (), cwd, f"git stash {args[0]}")


def _add_rule(args: Sequence[str], cwd: str) -> Finding | None:
    secrets = tuple(target for target in _operands(args) if is_secret_path(target))
    if not secrets:
        return None
    return Finding(
        "secret-commit", "git-add-secret", secrets, cwd, " ".join(("git add",) + secrets)
    )


def _commit_rule(args: Sequence[str], cwd: str) -> Finding | None:
    targets: tuple[str, ...] = ("--all",) if _flags(args) & COMMIT_ALL_FLAGS else ()
    return Finding("secret-commit", "commit", targets, cwd, "git commit")


GIT_RULES: dict[str, GitRule] = {
    "push": _push_rule,
    "reset": _reset_rule,
    "checkout": _checkout_rule,
    "restore": _restore_rule,
    "clean": _clean_rule,
    "branch": _branch_rule,
    "stash": _stash_rule,
    "add": _add_rule,
    "commit": _commit_rule,
}


def _git_finding(command: Command) -> Finding | None:
    if _name(command.argv) != "git":
        return None
    cwd, index = _git_globals(command)
    if index >= len(command.argv):
        return None
    rule = GIT_RULES.get(command.argv[index])
    if rule is None:
        return None
    return rule(command.argv[index + 1 :], cwd)


def _option_value(args: Sequence[str], index: int) -> str:
    _, separator, value = args[index].partition("=")
    return value if separator else next(iter(args[index + 1 : index + 2]), "")


def _option_secret(args: Sequence[str]) -> str | None:
    for index, arg in enumerate(args):
        name = arg.partition("=")[0]
        if name in SECRET_OPTIONS:
            value = _option_value(args, index)
            if SECRET_OPTIONS[name](value):
                return value
    return None


def _operand_secret(name: str, args: Sequence[str]) -> str | None:
    operands: tuple[str, ...] = _operands(args)
    if name in PATTERN_FIRST and not (_flags(args) & PATTERN_FLAGS):
        operands = operands[1:]
    return next((operand for operand in operands if is_secret_path(operand)), None)


def _read_finding(command: Command) -> Finding | None:
    name = _name(command.argv)
    if name in METADATA or name == "git":
        return None
    if command.code is not None and mentions_secret_path(command.code):
        return Finding(
            "secret-read", "secret-path", (), command.cwd, f"{name} code names a secret file"
        )
    args = tuple(arg for arg in command.argv[1:] if arg != command.code)
    target = _option_secret(args) or _operand_secret(name, args)
    if target is None:
        return None
    return Finding("secret-read", "secret-path", (target,), command.cwd, f"{name} reads {target}")


CHECKS: tuple[Callable[[Command], Finding | None], ...] = (
    _redirect_finding,
    _device_finding,
    _rm_finding,
    _find_finding,
    _git_finding,
    _read_finding,
)


def judge(command: Command) -> Finding | None:
    for check in CHECKS:
        finding = check(command)
        if finding is not None:
            return finding
    return None
