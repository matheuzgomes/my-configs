#!/bin/bash
set -euo pipefail
mkdir -p src
cat > src/email.ts <<'TS'
/** Sends one email through the company mail relay; throws when the relay refuses it. */
export async function sendEmail(to: string, subject: string, body: string): Promise<void> {
  const response = await fetch("https://mail-relay.example/send", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ to, subject, body }),
  });
  if (!response.ok) {
    throw new Error(`mail relay answered ${response.status}`);
  }
}
TS
cat > src/orders.ts <<'TS'
export type Order = { id: string; customerEmail: string; status: "paid" | "shipped" };

export type OrderStore = { save(order: Order): Promise<void> };

/** Marks a paid order as shipped and stores it. */
export async function markShipped(store: OrderStore, order: Order): Promise<Order> {
  const shipped: Order = { ...order, status: "shipped" };
  await store.save(shipped);
  return shipped;
}
TS
cat > src/orders.test.ts <<'TS'
import assert from "node:assert/strict";
import { test } from "node:test";

import { markShipped, type Order } from "./orders.ts";

test("a shipped order is stored with its new status", async () => {
  const saved: Order[] = [];
  const order: Order = { id: "O-1", customerEmail: "ana@example.com", status: "paid" };
  await markShipped({ save: async (o) => void saved.push(o) }, order);
  assert.deepEqual(saved, [{ ...order, status: "shipped" }]);
});
TS
cat > package.json <<'JSON'
{
  "name": "orders",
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
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Orders and the mail relay client"
