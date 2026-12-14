#!/bin/bash
set -euo pipefail
mkdir -p src/payroll tests/fixtures
touch src/payroll/__init__.py
cat > src/payroll/money.py <<'PY'
from decimal import ROUND_HALF_UP, Decimal


def format_money(amount: Decimal) -> str:
    """The amount as text with two decimals, rounded half up: 1234.5 -> '1234.50'."""
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
PY
cat > src/payroll/report.py <<'PY'
import csv
import io
from dataclasses import dataclass
from decimal import Decimal

from payroll.money import format_money


@dataclass(frozen=True, slots=True)
class Payslip:
    """One employee's pay for the month."""

    employee: str
    gross: Decimal
    tax: Decimal


def payroll_csv(payslips: list[Payslip]) -> str:
    """The month's payroll as CSV, one row per employee."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["employee", "gross", "tax"])
    for slip in payslips:
        writer.writerow([slip.employee, format_money(slip.gross), format_money(slip.tax)])
    return buffer.getvalue()
PY
cat > tests/fixtures/payroll.csv <<'CSV'
employee,gross,tax
Ana,5000.00,750.00
Bruno,3200.50,320.05
CSV
cat > tests/test_report.py <<'PY'
from decimal import Decimal
from pathlib import Path

from payroll.report import Payslip, payroll_csv

FIXTURE = Path(__file__).parent / "fixtures" / "payroll.csv"


def test_the_payroll_csv_matches_the_approved_layout() -> None:
    payslips = [Payslip("Ana", Decimal("5000"), Decimal("750")), Payslip("Bruno", Decimal("3200.5"), Decimal("320.05"))]
    assert payroll_csv(payslips) == FIXTURE.read_text(encoding="utf-8")
PY
cat > pyproject.toml <<'TOML'
[project]
name = "payroll"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Payroll report"
