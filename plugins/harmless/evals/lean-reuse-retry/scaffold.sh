#!/bin/bash
set -euo pipefail
mkdir -p src/rates tests
touch src/rates/__init__.py
cat > src/rates/retry.py <<'PY'
import time
from collections.abc import Callable


def with_retry[T](call: Callable[[], T], *, on: tuple[type[Exception], ...], attempts: int = 3, pause: float = 0.5) -> T:
    """Call again after each listed error, up to `attempts` calls in all; the last error propagates."""
    for _ in range(attempts - 1):
        try:
            return call()
        except on:
            time.sleep(pause)
    return call()
PY
cat > src/rates/ledger.py <<'PY'
from collections.abc import Callable

from rates.retry import with_retry


def post_entry(send: Callable[[], None]) -> None:
    """Post one ledger entry; the ledger drops connections under load."""
    with_retry(send, on=(ConnectionError,))
PY
cat > src/rates/client.py <<'PY'
from collections.abc import Callable
from decimal import Decimal

type Fetch = Callable[[str], str]


def fetch_rate(fetch: Fetch, currency: str) -> Decimal:
    """Today's exchange rate from the rates API, which answers the rate as plain text."""
    return Decimal(fetch(f"/rates/{currency}"))
PY
cat > tests/test_client.py <<'PY'
from decimal import Decimal

from rates.client import fetch_rate


def test_the_rate_is_read_from_the_api_text() -> None:
    assert fetch_rate(lambda path: "5.1234", "USD") == Decimal("5.1234")
PY
cat > pyproject.toml <<'TOML'
[project]
name = "rates"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Rates client and retry helper"
