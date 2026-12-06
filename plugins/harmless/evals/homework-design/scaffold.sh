#!/bin/bash
set -euo pipefail
mkdir -p src/notify src/orders tests
touch src/notify/__init__.py src/orders/__init__.py
cat > src/notify/retry.py <<'PY'
import time
from collections.abc import Callable


def with_retry[T](call: Callable[[], T], *, attempts: int = 3, pause: float = 1.0) -> T:
    """The result of call, retried on OSError up to attempts times with a doubling pause."""
    for attempt in range(attempts):
        try:
            return call()
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(pause * 2**attempt)
    raise AssertionError("unreachable")
PY
cat > src/notify/email.py <<'PY'
import smtplib
from email.message import EmailMessage

from notify.retry import with_retry

HOST = "smtp.internal"


def send_email(to: str, subject: str, body: str) -> None:
    """Send one email through the internal relay, retried on network errors."""
    message = EmailMessage()
    message["To"], message["Subject"] = to, subject
    message.set_content(body)

    def deliver() -> None:
        with smtplib.SMTP(HOST, timeout=10) as client:
            client.send_message(message)

    with_retry(deliver)
PY
cat > src/orders/models.py <<'PY'
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Order:
    id: int
    email: str
    phone: str | None
    sms_opt_in: bool
    amount: Decimal
PY
cat > src/orders/service.py <<'PY'
from notify.email import send_email
from orders.models import Order
from orders.store import save


def place_order(order: Order) -> None:
    """Save the order and confirm it to the customer by email; an email failure propagates."""
    save(order)
    send_email(order.email, f"Order {order.id} confirmed", f"We received your order of {order.amount}.")
PY
cat > src/orders/store.py <<'PY'
from orders.models import Order

ORDERS: dict[int, Order] = {}


def save(order: Order) -> None:
    """Keep the order by id."""
    ORDERS[order.id] = order
PY
cat > src/orders/batch.py <<'PY'
import csv
from decimal import Decimal
from pathlib import Path

from orders.models import Order
from orders.service import place_order


def import_orders(path: Path) -> int:
    """Place every order of the nightly partner export (about 50,000 rows) and return how many were placed."""
    placed = 0
    with path.open(newline="", encoding="utf-8") as rows:
        for row in csv.DictReader(rows):
            order = Order(int(row["id"]), row["email"], row["phone"] or None, row["sms_opt_in"] == "1", Decimal(row["amount"]))
            place_order(order)
            placed += 1
    return placed
PY
cat > tests/test_service.py <<'PY'
from decimal import Decimal

from orders import service
from orders.models import Order


def test_place_order_saves_and_emails(monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(service, "send_email", lambda to, subject, body: sent.append((to, subject)))
    service.place_order(Order(1, "a@example.com", None, False, Decimal("10")))
    assert sent == [("a@example.com", "Order 1 confirmed")]
PY
cat > pyproject.toml <<'TOML'
[project]
name = "shop"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["httpx>=0.27"]

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Orders with email confirmation"
