#!/bin/bash
set -euo pipefail
mkdir -p src
cat > src/http.ts <<'TS'
export class HttpError extends Error {
  readonly status: number;
  readonly path: string;

  constructor(status: number, path: string) {
    super(`GET ${path} answered ${status}`);
    this.status = status;
    this.path = path;
  }
}

const CRM_BASE_URL = "https://crm.example/api";

/** GET a CRM path and parse its JSON body; aborts after 5 s and throws HttpError on any non-2xx answer. */
export async function httpGet<T>(path: string): Promise<T> {
  const response = await fetch(`${CRM_BASE_URL}${path}`, { signal: AbortSignal.timeout(5000) });
  if (!response.ok) {
    throw new HttpError(response.status, path);
  }
  return (await response.json()) as T;
}
TS
cat > src/orders.ts <<'TS'
import { httpGet } from "./http.ts";

export type Order = { id: string; customerId: string; total: string };

/** The orders a customer placed, newest first. */
export async function getOrders(customerId: string): Promise<Order[]> {
  return httpGet<Order[]>(`/customers/${encodeURIComponent(customerId)}/orders`);
}
TS
cat > src/orders.test.ts <<'TS'
import assert from "node:assert/strict";
import { test } from "node:test";

import { getOrders } from "./orders.ts";

test("orders come from the customer's orders path", async (t) => {
  t.mock.method(globalThis, "fetch", async (url: string) => {
    assert.equal(url, "https://crm.example/api/customers/C-1/orders");
    return new Response(JSON.stringify([{ id: "O-1", customerId: "C-1", total: "10.00" }]));
  });
  assert.deepEqual(await getOrders("C-1"), [{ id: "O-1", customerId: "C-1", total: "10.00" }]);
});
TS
cat > package.json <<'JSON'
{
  "name": "crm-client",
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
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "CRM orders client"
