#!/bin/bash
set -euo pipefail
mkdir -p src/reports tests
touch src/reports/__init__.py
cat > src/reports/sales.py <<'PY'
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Sale:
    """One line of the daily sales report."""

    sku: str
    quantity: int
    amount: Decimal
PY
cat > src/reports/export.py <<'PY'
import csv
import io

from reports.sales import Sale


def sales_to_csv(sales: list[Sale]) -> str:
    """The sales as CSV text with a header row."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["sku", "quantity", "amount"])
    for sale in sales:
        writer.writerow([sale.sku, sale.quantity, str(sale.amount)])
    return buffer.getvalue()
PY
cat > tests/test_export.py <<'PY'
from decimal import Decimal

from reports.export import sales_to_csv
from reports.sales import Sale


def test_csv_has_a_header_and_one_row_per_sale() -> None:
    sales = [Sale("A-1", 2, Decimal("10.50"))]
    assert sales_to_csv(sales) == "sku,quantity,amount\r\nA-1,2,10.50\r\n"
PY
cat > pyproject.toml <<'TOML'
[project]
name = "reports"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Sales CSV export"
