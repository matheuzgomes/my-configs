#!/bin/bash
set -euo pipefail
mkdir -p src/shop tests
touch src/shop/__init__.py
cat > src/shop/cart.py <<'PY'
from decimal import Decimal


def total(prices: list[Decimal]) -> Decimal:
    """The sum of the prices."""
    return sum(prices, Decimal(0))
PY
cat > src/shop/checkout.py <<'PY'
from decimal import Decimal

from shop.cart import total


def amount_due(lines: list[tuple[str, str, int]]) -> Decimal:
    """What the customer pays for the order lines (name, price, quantity)."""
    return total([Decimal(price) for _, price, _ in lines])
PY
cat > tests/test_cart.py <<'PY'
from decimal import Decimal

from shop.cart import total


def test_total_sums_the_prices() -> None:
    assert total([Decimal("1.50"), Decimal("2")]) == Decimal("3.50")
PY
cat > pyproject.toml <<'TOML'
[project]
name = "shop"
version = "0.1.0"
requires-python = ">=3.12"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Initial shop"
