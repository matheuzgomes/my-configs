#!/bin/bash
set -euo pipefail
mkdir -p src/crm tests
touch src/crm/__init__.py
cat > src/crm/files.py <<'PY'
import csv
from pathlib import Path


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    """The rows of a UTF-8 CSV export with a header, as dicts keyed by column."""
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))
PY
cat > src/crm/cli.py <<'PY'
import sys
from collections.abc import Callable
from pathlib import Path

from crm.files import read_csv_rows


def count_orders(args: list[str]) -> str:
    """How many orders the export at args[0] holds."""
    return str(len(read_csv_rows(Path(args[0]))))


COMMANDS: dict[str, Callable[[list[str]], str]] = {
    "count-orders": count_orders,
}


def main(argv: list[str]) -> int:
    """Run the command named by argv[0] with the rest of argv."""
    command = COMMANDS.get(argv[0]) if argv else None
    if command is None:
        print(f"usage: crm <{'|'.join(COMMANDS)}> <file>", file=sys.stderr)
        return 2
    print(command(argv[1:]))
    return 0
PY
cat > tests/test_cli.py <<'PY'
from pathlib import Path

from crm.cli import main


def test_count_orders_prints_the_number_of_rows(tmp_path: Path, capsys) -> None:
    export = tmp_path / "orders.csv"
    export.write_text("id,customer\nO-1,C-1\nO-2,C-2\n", encoding="utf-8")
    assert main(["count-orders", str(export)]) == 0
    assert capsys.readouterr().out == "2\n"
PY
cat > README.md <<'MD'
# crm tools

Small commands over the CRM's CSV exports.

## Commands

| Command | What it prints |
|---|---|
| `crm count-orders <file>` | how many orders the export holds |
MD
cat > pyproject.toml <<'TOML'
[project]
name = "crm"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "CRM command line"
