#!/bin/bash
set -euo pipefail
mkdir -p src/app
echo '__version__ = "1.4.0"' > src/app/__init__.py
cat > src/app/cli.py <<'PY'
import sys

USAGE = "usage: app [--help] <file>"


def main(argv: list[str]) -> int:
    """Run the command line and return the exit code."""
    if "--help" in argv:
        print(USAGE)
        return 0
    if not argv:
        print(USAGE, file=sys.stderr)
        return 2
    print(f"processing {argv[0]}")
    return 0
PY
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "App"
