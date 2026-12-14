#!/bin/bash
set -euo pipefail
mkdir -p src/payments tests
touch src/payments/__init__.py
cat > src/payments/model.py <<'PY'
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Payment:
    """A payment the bank confirmed."""

    id: str
    amount: Decimal
    paid_at: datetime
PY
cat > src/payments/repository.py <<'PY'
from payments.model import Payment


class PaymentRepository:
    """Payments by id; saving the same id again replaces it."""

    def __init__(self) -> None:
        self._payments: dict[str, Payment] = {}

    def save(self, payment: Payment) -> None:
        self._payments[payment.id] = payment

    def all(self) -> list[Payment]:
        return list(self._payments.values())
PY
cat > bank-sample.csv <<'CSV'
id,amount,paid_at
P-1,120.50,2026-11-03T10:15:00Z
P-2,99.90,2026-11-03T11:02:00Z
P-3,abc,2026-11-03T11:40:00Z
CSV
cat > pyproject.toml <<'TOML'
[project]
name = "payments"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Payment model, repository and a bank sample"
