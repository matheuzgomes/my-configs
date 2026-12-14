"""PreToolUse hook for Bash: denies every productdoc run that does not go through scripts/productdoc.sh."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guardlib.answer import Payload, guarded
from guardlib.rules import Answer
from guardlib.shell import commands, strip_wrappers

WRAPPER: Path = Path(__file__).resolve().parent.parent / "scripts" / "productdoc.sh"
REASON: str = (
    f"Blocked: run productdoc only through {WRAPPER} (validate, serve, list, snippet, check or setup); "
    "it runs the pinned cache and keeps telemetry, sharing and the font request off, so nothing leaves this machine."
)
BINARIES: frozenset[str] = frozenset({"product-doc", "diffmap"})
RUNNERS: frozenset[str] = frozenset({"npx", "pnpx", "bunx", "node", "deno", "corepack", "volta", "mise", "fnm"})
MANAGERS: frozenset[str] = frozenset({"npm", "pnpm", "yarn", "bun"})
SAFE_VERBS: frozenset[str] = frozenset(
    {"install", "i", "add", "remove", "uninstall", "rm", "un", "view", "info", "show", "v", "ls", "list", "outdated", "why", "pack", "search", "update", "up", "upgrade", "link", "rebuild", "dedupe", "prune"}
)
MENTION: re.Pattern[str] = re.compile(
    r"(?:^|[\s='\":])(?:product-doc|@tanishqkancharla/diffmap|diffmap)(?:$|[\s@'\"])"
    r"|node_modules/(?:product-doc|@tanishqkancharla/diffmap|\.bin/(?:product-doc|diffmap))(?:/|$)"
)


def mentions_package(words: list[str]) -> bool:
    """True when some word names productdoc's package, bare, versioned, quoted or inside a path."""
    return any(MENTION.search(word) for word in words)


def first_verb(argv: list[str]) -> str:
    """The first word after the program that is not an option, or an empty string."""
    return next((word for word in argv[1:] if not word.startswith("-")), "")


def runs_productdoc(argv: list[str]) -> bool:
    """True when the argv, with its wrappers stripped, runs productdoc in any of its forms."""
    if not argv:
        return False
    head = argv[0]
    if head in BINARIES:
        return True
    if head in RUNNERS:
        return mentions_package(argv[1:])
    if head in MANAGERS:
        return first_verb(argv) not in SAFE_VERBS and mentions_package(argv[1:])
    return False


def decide(payload: Payload) -> Answer | None:
    """Deny the first Bash simple command that runs productdoc outside the wrapper."""
    if payload.get("tool_name") != "Bash":
        return None
    tool_input: object = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command: object = tool_input.get("command")
    if not isinstance(command, str):
        return None
    cwd: object = payload.get("cwd")
    for simple in commands(command, cwd if isinstance(cwd, str) else ""):
        if runs_productdoc(strip_wrappers(list(simple.argv))):
            return Answer("deny", REASON)
    return None


if __name__ == "__main__":
    raise SystemExit(guarded(decide))
