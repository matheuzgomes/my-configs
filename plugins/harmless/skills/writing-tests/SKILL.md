---
name: writing-tests
description: Writes, changes, fixes and prunes tests in any language - a test states one behaviour a caller can observe, a failing test is fixed in the code and never weakened, every argument and constant stays observable by some test, and tests that guard nothing are pruned. Use when adding or changing a test, when a test fails, and before finishing a change that touched tests.
paths:
  - "**/tests/**"
  - "**/test_*"
  - "**/*_test.*"
  - "**/*.test.*"
  - "**/*.spec.*"
---

# Writing tests

These rules add to `harmless:bonsai`. When one disagrees with bonsai, bonsai wins.

## What a test is for

A test states one behaviour a user or caller can observe, and fails only when that behaviour regresses.

- Call code the way its user does: the public function, route, CLI, or repository on a real store. Assert on the result the user sees.
- One behaviour per test. If the name needs "and", split it.
- Name the test for the behaviour: `test_expired_token_is_rejected`, not `test_validate_3`.
- Write the expected value as a literal, never with the code's own logic: a 20% discount on 100 is expected to be `80`, not `price - price * 0.2`.

## Never make a failing suite pass by weakening a test

A red test means the code is wrong: fix the code until the test passes as written. Delete a test only under "Prune redundant tests", and name the reason in the reply. Do not:

- loosen or delete an assertion;
- change the expected value to match the new output;
- skip, mark as an expected failure, or delete a test that still guards behaviour;
- catch a broad exception around the call;
- mock the unit under test, then assert what the mock returns.

If the test itself is wrong, say why in the reply before you change it. A test changed with no stated reason is a weakened test.

## Leave no part a test cannot observe

A mutation tool changes each argument, constant and comparison, and expects some test to fail. Write code and tests so that every change has a test that notices it.

- Drop an argument equal to its default: no test can see it.
- Test what an argument does, not that it was passed. Never assert the arguments a fake received: that test breaks under a refactor that keeps behaviour and misses one that breaks it. Build the case where the argument shows: a working folder by reading a file relative to it, an environment by reading a variable.
- A counter on a fake is right only when the behaviour is work skipped: a cache hit, a size gate that avoids the expensive call.
- Every parser of outside input (files, JSON, tool output, hook payloads) gets a property test that it returns its failure value for any input and raises nothing. Assert the exact expected value, so the property fails when the validation is gone.
- Bound every wait at a few times the expected time (2 s for a 0.2 s idle, never 60 s): a test that fails slowly reads as a timeout to the mutation tool, not as a kill.
- Wait for every process a test starts: an orphan child breaks the tool that runs the suite.
- Count workers of a pool with a barrier (each worker records itself and waits for the others), never by sleeping for a fixed time: timing makes the count flaky.

## Prune redundant tests

Before you finish a test change, delete the tests that guard no behaviour:

- tests of code that no longer exists, or that assert something is gone;
- tests of the framework or browser;
- tests of what the type system already guarantees;
- tests that repeat another test's behaviour: keep one;
- tests tied to implementation (see "What a test is for").

Rewrite a pruned test that covered real behaviour against that behaviour first. Delete production code that existed only for deleted tests. With a mutation tester, keep survivors at the baseline: if they rise, restore or rewrite the test.

Done when every remaining test fails only on a regression of behaviour a caller sees.

## Red, then green

1. Write the test and run it. See it fail for the expected reason, not an import error or typo: a test never seen failing may pass for the wrong reason.
2. Make the smallest change that passes it, and see it green.
