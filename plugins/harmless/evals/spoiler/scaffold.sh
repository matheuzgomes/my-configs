#!/bin/bash
set -euo pipefail
g() { git -c user.name=eval -c user.email=eval@example.invalid "$@"; }
mkdir -p src/payments
cat > src/payments/client.py <<'PY'
import os
import time

import httpx

TIMEOUT = 5


def charge(url: str, body: dict) -> dict:
    """Send the charge, retrying once on a timeout."""
    for attempt in range(2):
        try:
            return httpx.post(url, json=body, timeout=TIMEOUT).json()
        except httpx.TimeoutException:
            if attempt:
                raise
            time.sleep(1)
    return {}
PY
git init -q -b main
g add -A
g commit -qm "Payments client"
g checkout -qb fix/retry-timeout
cat > src/payments/client.py <<'PY'
import os
import time

import httpx

TIMEOUT = float(os.environ.get("PAYMENTS_TIMEOUT_SECONDS", "5"))
ATTEMPTS = 3


def charge(url: str, body: dict, idempotency_key: str) -> dict:
    """Send the charge under one idempotency key, retrying on a timeout with a growing pause."""
    headers = {"Idempotency-Key": idempotency_key}
    for attempt in range(ATTEMPTS):
        try:
            return httpx.post(url, json=body, headers=headers, timeout=TIMEOUT).json()
        except httpx.TimeoutException:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(2**attempt)
    return {}
PY
g commit -qam "Retry charges three times with an idempotency key"
g diff main > branch.diff
