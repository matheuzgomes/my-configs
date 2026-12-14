#!/bin/bash
set -euo pipefail
mkdir -p src
cat > src/events.ts <<'TS'
const processed = new Set<string>();

/** Whether a webhook event with this id was already handled; the provider redelivers events. */
export function seen(eventId: string): boolean {
  return processed.has(eventId);
}

/** Records that the event was handled, so a redelivery is skipped. */
export function remember(eventId: string): void {
  processed.add(eventId);
}
TS
cat > src/invoices.ts <<'TS'
export type Invoice = { id: string; status: "open" | "paid" | "refunded" };

const invoices = new Map<string, Invoice>();

export function saveInvoice(invoice: Invoice): void {
  invoices.set(invoice.id, invoice);
}

export function getInvoice(id: string): Invoice | undefined {
  return invoices.get(id);
}

/** Marks the invoice paid; throws when the id is unknown. */
export function markPaid(id: string): void {
  const invoice = invoices.get(id);
  if (invoice === undefined) {
    throw new Error(`unknown invoice ${id}`);
  }
  invoices.set(id, { ...invoice, status: "paid" });
}

/** Marks the invoice refunded; throws when the id is unknown. */
export function markRefunded(id: string): void {
  const invoice = invoices.get(id);
  if (invoice === undefined) {
    throw new Error(`unknown invoice ${id}`);
  }
  invoices.set(id, { ...invoice, status: "refunded" });
}
TS
cat > src/webhooks.ts <<'TS'
import { remember, seen } from "./events.ts";
import { markRefunded } from "./invoices.ts";

export type WebhookEvent = { id: string; type: string; invoiceId: string };

/** Handles payment.refunded: the invoice becomes refunded once, however often the event arrives. */
export function handleRefund(event: WebhookEvent): void {
  if (seen(event.id)) {
    return;
  }
  markRefunded(event.invoiceId);
  remember(event.id);
}
TS
cat > src/webhooks.test.ts <<'TS'
import assert from "node:assert/strict";
import { test } from "node:test";

import { getInvoice, saveInvoice } from "./invoices.ts";
import { handleRefund } from "./webhooks.ts";

test("a redelivered refund is applied once", () => {
  saveInvoice({ id: "I-1", status: "paid" });
  handleRefund({ id: "E-1", type: "payment.refunded", invoiceId: "I-1" });
  assert.equal(getInvoice("I-1")?.status, "refunded");
  saveInvoice({ id: "I-1", status: "paid" });
  handleRefund({ id: "E-1", type: "payment.refunded", invoiceId: "I-1" });
  assert.equal(getInvoice("I-1")?.status, "paid");
});
TS
cat > package.json <<'JSON'
{
  "name": "billing-webhooks",
  "version": "0.1.0",
  "type": "module",
  "scripts": { "test": "node --experimental-strip-types --test 'src/**/*.test.ts'" }
}
JSON
cat > tsconfig.json <<'JSON'
{
  "compilerOptions": {
    "target": "ES2023",
    "module": "NodeNext",
    "strict": true,
    "allowImportingTsExtensions": true,
    "noEmit": true
  }
}
JSON
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Billing webhooks"
