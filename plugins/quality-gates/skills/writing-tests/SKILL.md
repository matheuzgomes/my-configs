---
name: writing-tests
description: Write, change, fix or prune Python tests. Use when adding a test, when a test fails or the test gate blocks a skip, xfail or empty assert, for hypothesis property tests and large-volume tests, and before stopping after any Python change.
---

# Writing tests

## What a test is for

A test states one behaviour a user or caller can observe, and fails only when that behaviour regresses.

- Call code the way its user does: the public function, route, CLI, or repository on a real store. Assert on the result the user sees.
- One behaviour per test. If the name needs "and", split it.
- Name the test for the behaviour: `test_expired_token_is_rejected`, not `test_validate_3`.
- Write the expected value as a literal, never with the code's own logic: `assert apply_discount(100, 0.2) == 80`, not `== price - price * 0.2`.

## Never make a failing suite pass by weakening a test

A red test means the code is wrong. Delete a test only under "Prune redundant tests", and name the reason in the reply. Do not:

- loosen or delete an assertion;
- change the expected value to match the new output;
- skip, xfail, or delete a test that still guards behaviour;
- catch a broad exception around the call;
- mock the unit under test, then assert what the mock returns.

If the test itself is wrong, say why in the reply before you change it. A test changed with no stated reason is a weakened test.

## What the gate blocks

| Blocked | Do instead |
|---|---|
| `skip`, `skipif`, `xfail`, `importorskip`, `skipTest`, `expectedFailure`, also through aliases or `getattr` | Make the test pass. Delete it only if it guards no behaviour (see Prune). |
| hypothesis `suppress_health_check` | Build valid input in the strategy; with `@given`, build the object inside the test or use a wider-scoped fixture, not a function-scoped one |
| hypothesis `max_examples` below 100 | Use an int literal of 100 or more |
| hypothesis `phases=` | Keep the default phases |
| hypothesis settings with `**options` | Pass each option by name |
| `parametrize` with an empty list | Give it cases. Delete it only if it guards no behaviour (see Prune). |
| assert on a constant or tautology (`assert True`, `assert [1]`, `assert x == x`, `assert len(x) >= 0`) | Assert on the value the user sees |
| a test function with no check. Counted as checks: an `assert` on a non-constant; `pytest.raises`, `pytest.warns` or `pytest.fail` (with `pytest.raises`/`pytest.warns`, only when the body reads a value); a method call whose name starts with `assert` or `_assert` on any object (`self.assertEqual`, `mock.assert_called_once()`); a bare call to a helper named `assert*` or `_assert*` only when that helper itself performs one of these checks and is defined in the test module or imported from a module under `tests/`. Anything else is no check. | Assert on the result. Delete it only if it guards no behaviour (see Prune). |

The skip, settings, parametrize and constant rules apply to every file under `tests/`, conftest included. The no-assertion rule applies to collected test functions in `test_*.py` or `*_test.py`.

## Property-based tests for pure logic

Use hypothesis for invariants that hold for every input: round trip, idempotence, ordering, antisymmetry.

```python
from hypothesis import given, settings, strategies as st

@settings(max_examples=100)
@given(st.lists(st.integers()))
def test_sorting_twice_changes_nothing(items):
    assert sorted(sorted(items)) == sorted(items)
```

- Keep `max_examples` at 100 or more, as an int literal, and the default health checks and phases.
- Build valid input in the strategy (`st.builds`, `min_value=`), not with `assume` or `.filter`.
- Pin a past failing case with `@example(...)` on the same property.

## Large-volume tests

For volume, batching or performance work, test realistic data (the real batch size, thousands of rows). Mark the test so the default run leaves it out:

```python
@pytest.mark.slow
def test_import_stores_every_row():
    ...
```

Register the marker under `[tool.pytest.ini_options]` `markers`: the config guard treats `markers` as a neutral change, so you may add it. Run the test with `-m slow` whenever the change touches volume. Do not add `addopts = -m "not slow"` to leave it out of the default run: the config guard treats `addopts` as unknown and asks the developer first, so ask for that approval and wait for it. Until then the marked test runs in the default suite too. Assert on outcomes (every row stored), not elapsed time, unless the task is a timing budget.

## Leave no part a test cannot observe

A mutation tool changes each argument, constant and comparison, and expects some test to fail. Write code and tests so that every change has a test that notices it.

- Drop an argument equal to its default (`check=False`, `text=False`, `encoding="utf-8"` on `.encode()`): no test can see it.
- Test what an argument does, not that it was passed. Never assert the arguments a fake received (`calls == [...]`, `kwargs["check"] is False`): that test breaks under a refactor that keeps behaviour and misses one that breaks it. Build the case where the argument shows: `cwd=folder` by reading a file relative to the folder, `env=` by reading a variable, `errors="replace"` by bytes that are not UTF-8, `start_new_session=True` by `os.getsid(0) == os.getpid()` in the child.
- A counter on a fake is right only when the behaviour is work skipped: a cache hit, a size gate that avoids the expensive call.
- Every parser of outside input (files, JSON, tool output, hook payloads) gets a property that it returns its failure value for any input and raises nothing: `st.binary()`, `st.text()`, `st.recursive(...)` for nested data. Assert the exact expected value, so the property fails when the validation is gone.
- Bound every wait at a few times the expected time (`join(timeout=2)` for a 0.2 s idle, never 60 s): a test that fails slowly reads as a timeout to the mutation tool, not as a kill.
- Wait for every process a test starts (`Popen(...).wait()`): an orphan child breaks the tool that runs the suite.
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

When an honest test is impractical, write none and say so in the reply.

## Before you stop

The gate judges your tests at the stop. It reads the report every pytest run of the session writes, so piping the output through `tail` or `grep` changes nothing. When your last run came before your last Python edit, the gate runs the test files itself: the ones you changed, the ones that failed earlier and the ones of your last run. Four things must hold:

- No test that passed before your changes fails now. A failure that was already there before your changes is not yours and does not block.
- Every test that failed during the session passes, or is one the repository's own pytest configuration leaves out.
- Every test file you changed holds tests pytest collects.
- The lines you added to source files ran in a test. The gate reads the coverage of your last run and names the lines no test executed.

A run through unittest, tox or `make` that leaves no report is judged by its summary line, which must show "N passed" and no "N failed" or "N error". When the gates let something through, the pull request body must carry the block the hook gives you, unchanged.
