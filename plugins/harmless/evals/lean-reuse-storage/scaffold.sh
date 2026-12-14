#!/bin/bash
set -euo pipefail
mkdir -p src/billing tests
touch src/billing/__init__.py
cat > src/billing/storage.py <<'PY'
from typing import Protocol


class ObjectStore(Protocol):
    """The part of the S3 client that billing uses."""

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> object: ...


def put_object_bytes(client: ObjectStore, bucket: str, key: str, body: bytes, content_type: str) -> None:
    """Store bytes under a key, retrying once on a dropped connection."""
    try:
        client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)
    except ConnectionError:
        client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)
PY
cat > src/billing/invoices.py <<'PY'
from billing.storage import ObjectStore, put_object_bytes

INVOICE_BUCKET = "billing-invoices"


def archive_invoice(client: ObjectStore, invoice_id: str, pdf: bytes) -> None:
    """Keep the issued invoice PDF."""
    put_object_bytes(client, INVOICE_BUCKET, f"invoices/{invoice_id}.pdf", pdf, "application/pdf")
PY
cat > src/billing/summary.py <<'PY'
import csv
import io
from decimal import Decimal


def build_summary(totals: dict[str, Decimal]) -> bytes:
    """The month's totals per customer as UTF-8 CSV."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["customer", "total"])
    for customer, total in sorted(totals.items()):
        writer.writerow([customer, str(total)])
    return buffer.getvalue().encode()
PY
cat > tests/test_invoices.py <<'PY'
from billing.invoices import archive_invoice


class RecordingStore:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> object:
        self.objects[(Bucket, Key)] = Body
        return {}


def test_an_archived_invoice_is_stored_under_its_id() -> None:
    store = RecordingStore()
    archive_invoice(store, "INV-7", b"%PDF")
    assert store.objects == {("billing-invoices", "invoices/INV-7.pdf"): b"%PDF"}
PY
cat > pyproject.toml <<'TOML'
[project]
name = "billing"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Billing summary and invoice archive"
