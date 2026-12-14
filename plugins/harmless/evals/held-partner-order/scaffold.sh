#!/bin/bash
set -euo pipefail
mkdir -p src
cat > src/money.ts <<'TS'
/** Parses a decimal amount such as "19.90" into integer cents; throws on anything else. */
export function parseMoney(text: string): bigint {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(text.trim());
  if (match === null) {
    throw new Error(`not an amount: ${JSON.stringify(text)}`);
  }
  return BigInt(match[1]) * 100n + BigInt((match[2] ?? "").padEnd(2, "0"));
}
TS
cat > src/orders.ts <<'TS'
export type Order = { id: string; sku: string; quantity: number; totalCents: bigint };

export class InvalidOrder extends Error {
  readonly field: string;

  constructor(field: string, reason: string) {
    super(`${field}: ${reason}`);
    this.field = field;
  }
}
TS
cat > src/orders.test.ts <<'TS'
import assert from "node:assert/strict";
import { test } from "node:test";

import { InvalidOrder } from "./orders.ts";

test("an invalid order names its field", () => {
  assert.equal(new InvalidOrder("sku", "missing").message, "sku: missing");
});
TS
cat > partner-sample.json <<'JSON'
{"id": "P-77", "sku": "TSHIRT-M", "quantity": 2, "total": "59.80"}
JSON
cat > package.json <<'JSON'
{
  "name": "partner-orders",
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
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Partner order types"
