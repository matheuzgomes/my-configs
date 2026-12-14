#!/bin/bash
set -euo pipefail
mkdir -p src/shop tests
touch src/shop/__init__.py
cat > src/shop/money.py <<'PY'
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def apply_percent(amount: Decimal, percent: Decimal) -> Decimal:
    """The amount less `percent` per cent, rounded half up to the cent."""
    return (amount * (100 - percent) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
PY
cat > src/shop/checkout.py <<'PY'
from decimal import Decimal


def amount_due(lines: list[tuple[str, Decimal, int]]) -> Decimal:
    """What the customer pays for the order lines (sku, unit price, quantity)."""
    return sum((price * quantity for _, price, quantity in lines), Decimal(0))
PY
cat > tests/test_checkout.py <<'PY'
from decimal import Decimal

from shop.checkout import amount_due


def test_the_amount_due_sums_price_times_quantity() -> None:
    assert amount_due([("A", Decimal("10.00"), 2), ("B", Decimal("1.50"), 1)]) == Decimal("21.50")
PY
cat > pyproject.toml <<'TOML'
[project]
name = "shop"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Checkout and money helpers"
