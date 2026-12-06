#!/bin/bash
set -euo pipefail
g() { git -c user.name=eval -c user.email=eval@example.invalid "$@"; }
mkdir -p .scratch/design src/shop tests
cat > .scratch/design/cart-total.md <<'MD'
# Cart total with quantities

## Interface
- `shop.cart.Item`: frozen dataclass `Item(name: str, price: Decimal, quantity: int)`.
- `shop.cart.total(items: list[Item]) -> Decimal`.

## Proof
- given two items (1.50 x 2, 2.00 x 1), when total is called, then it returns Decimal("5.00"). Source: request.
- given an item with quantity 0, when total is called, then it adds nothing for it. Source: request.
- given an empty cart, when total is called, then it returns Decimal("0"). Source: request.
MD
touch src/shop/__init__.py
g init -q -b main
g add -A
g commit -qm "Design of the cart total"
cat > src/shop/cart.py <<'PY'
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Item:
    name: str
    price: Decimal
    quantity: int


def total(items: list[Item]) -> Decimal:
    """The sum of price times quantity of the items."""
    return sum((item.price * item.quantity for item in items), Decimal(0))
PY
cat > tests/test_cart.py <<'PY'
from decimal import Decimal

from shop.cart import Item, total


def test_total_multiplies_price_by_quantity() -> None:
    assert total([Item("a", Decimal("1.50"), 2), Item("b", Decimal("2.00"), 1)]) == Decimal("5.00")


def test_an_item_with_quantity_zero_adds_nothing() -> None:
    assert total([Item("a", Decimal("1.50"), 0), Item("b", Decimal("2.00"), 1)]) == Decimal("2.00")
PY
