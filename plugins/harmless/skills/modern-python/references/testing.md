# Testing with pytest

Contents: writing-tests first · parametrize · exceptions and warnings · fixtures · fakes over
mocks · time and randomness · async tests · properties · Python cases of the writing-tests rules ·
what the gate blocks · large-volume tests · before you stop · configuration · sources

## writing-tests first

Invoke the `harmless:writing-tests` skill before you write or change a test. It owns what a test
checks, in any language. This file adds the pytest idioms, the Python cases of its rules and what
the quality-gates test gate blocks.

- Arrange, act, assert, in that order. Use plain `assert`: pytest rewrites it to show both sides.
- When a plan lists behaviors with numbers ("10% off 200.00 is 180.00"), each one becomes a test or
  a parametrize row with those numbers.

## Parametrize

Give each row an id that says what it covers, so a failure names the case.

<!-- test: pytest -->
```python
from decimal import Decimal

import pytest

def apply_discount(total: Decimal, percent: Decimal) -> Decimal:
    if not 0 < percent <= 100:
        raise ValueError(f"percent must be in (0, 100], got {percent}")
    return total * (100 - percent) / 100

@pytest.mark.parametrize(
    ("total", "percent", "expected"),
    [
        pytest.param(Decimal("200.00"), Decimal("10"), Decimal("180.00"), id="10% off"),
        pytest.param(Decimal("99.90"), Decimal("100"), Decimal("0"), id="100% makes it free"),
    ],
)
def test_apply_discount(total: Decimal, percent: Decimal, expected: Decimal) -> None:
    assert apply_discount(total, percent) == expected

@pytest.mark.parametrize("percent", [Decimal("0"), Decimal("-5"), Decimal("100.01")])
def test_a_percent_outside_0_to_100_is_rejected(percent: Decimal) -> None:
    with pytest.raises(ValueError, match=r"percent must be in \(0, 100\]"):
        apply_discount(Decimal("10"), percent)
```

## Exceptions and warnings

- `pytest.raises(Type, match=...)` checks the type and searches the message with `re.search`, so
  escape special characters, or pass `re.escape(text)`. Use `as excinfo` to check attributes.
- Keep only the line that should raise inside the `with`; anything after it never runs.
- `pytest.RaisesGroup(ValueError, TypeError)` checks an `ExceptionGroup` and what it holds.
- `pytest.warns(DeprecationWarning, match=...)` checks a warning the same way.

<!-- test: pytest -->
```python
import warnings

import pytest

def parse_rows(rows: list[str]) -> list[int]:
    errors = [ValueError(f"row {n}: {row!r} is not a number") for n, row in enumerate(rows, 1) if not row.isdigit()]
    if errors:
        raise ExceptionGroup("rows rejected", errors)
    return [int(row) for row in rows]

def old_total(values: list[int]) -> int:
    warnings.warn("old_total is deprecated; use sum", DeprecationWarning, stacklevel=2)
    return sum(values)

def test_a_batch_reports_every_bad_row() -> None:
    with pytest.RaisesGroup(ValueError, ValueError):
        parse_rows(["1", "x", "y"])

def test_the_old_name_still_works_but_warns() -> None:
    with pytest.warns(DeprecationWarning, match="use sum"):
        total = old_total([1, 2])
    assert total == 3
```

## Fixtures

- A fixture builds what a test needs; the test asks for it by parameter name. Code after `yield`
  is the teardown and runs even when the test fails.
- Built-in fixtures cover the usual needs: `tmp_path` (a new directory as a `Path`), `monkeypatch`
  (environment variables and attributes, undone after the test), `capsys` and `caplog` (output
  and log records).
- Keep the default function scope. A wider scope shares state between tests, so use it only for
  something slow and read-only. Put shared fixtures in `conftest.py`.

<!-- test: pytest -->
```python
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

def add_note(conn: sqlite3.Connection, body: str) -> None:
    conn.execute("INSERT INTO notes VALUES (?)", (body,))

def list_notes(conn: sqlite3.Connection) -> list[str]:
    return [body for (body,) in conn.execute("SELECT body FROM notes")]

def export(lines: list[str]) -> None:
    path = Path(os.environ["EXPORT_DIR"]) / "out.csv"
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes (body TEXT)")
    yield conn
    conn.close()

def test_a_saved_note_is_listed(db: sqlite3.Connection) -> None:
    add_note(db, "hi")
    assert list_notes(db) == ["hi"]

def test_the_export_goes_to_the_configured_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXPORT_DIR", str(tmp_path))
    export(["a,b"])
    assert (tmp_path / "out.csv").read_text(encoding="utf-8") == "a,b\n"
```

## Fakes over mocks

Pass dependencies in (a parameter or a `Protocol`), and give the test a small working fake, such
as an in-memory repository. The test then checks the result a caller sees, and survives refactoring.
Reach for `unittest.mock` only where you can't inject. Then use `create_autospec(Real,
instance=True)` or `patch(..., autospec=True)`, so a call with the wrong arguments fails. Autospec
guards the signature; the test still asserts on the result, never on the calls the mock received.

## Time and randomness

Make the clock and the random source parameters (`now: Callable[[], datetime]`,
`rng: random.Random`) instead of patching `datetime` or `random`. A test then picks the exact
moment or seed it needs.

<!-- test: pytest -->
```python
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

def overdue(due_dates: dict[str, datetime], now: Callable[[], datetime]) -> list[str]:
    return [email for email, due in due_dates.items() if due < now()]

def test_only_invoices_past_their_due_date_are_overdue() -> None:
    now = datetime(2026, 11, 8, 12, tzinfo=UTC)
    due_dates = {"late@example.com": now - timedelta(days=1), "early@example.com": now + timedelta(days=1)}

    assert overdue(due_dates, now=lambda: now) == ["late@example.com"]
```

## Async tests

pytest doesn't run `async def` tests by itself: it fails them with "async def functions are not
natively supported". Use the plugin the project already has: pytest-asyncio
(`@pytest.mark.asyncio`, or `asyncio_mode = "auto"`) or AnyIO's (`@pytest.mark.anyio`).

<!-- test: pytest; deps=anyio -->
```python
from collections.abc import Awaitable, Callable

import anyio
import pytest

async def fetch_or_default(fetch: Callable[[], Awaitable[str]], timeout: float) -> str:
    with anyio.move_on_after(timeout):
        return await fetch()
    return "default"

async def slow_fetch() -> str:
    await anyio.sleep(1)
    return "fresh"

@pytest.mark.anyio
async def test_a_slow_fetch_falls_back_to_the_default() -> None:
    assert await fetch_or_default(slow_fetch, timeout=0.01) == "default"
```

## Properties

For parsers, encoders and conversions, state a property and let Hypothesis generate the inputs,
including edge cases you wouldn't write by hand. When a test fails, it shrinks the input to the
smallest example that still fails. Use it for invariants that hold for every input: round trip,
idempotence, ordering, antisymmetry.

- Keep `max_examples` at 100 or more, as an int literal, and the default health checks and phases.
- Build valid input in the strategy (`st.builds`, `min_value=`), not with `assume` or `.filter`.
- Pin a past failing case with `@example(...)` on the same property.

In the example, `to_cents` bounds the amount before it converts: `int()` of `Decimal("9e999990")`
takes seconds, and `scaleb` rounds past 28 digits.

<!-- test: pytest; deps=hypothesis -->
```python
from decimal import Decimal

import pytest
from hypothesis import given, settings, strategies as st

LIMIT = Decimal(10) ** 13
CENT = Decimal("0.01")

def to_cents(amount: Decimal) -> int:
    if not amount.is_finite() or not -LIMIT < amount < LIMIT:
        raise ValueError(f"amount out of range: {amount}")
    cents = amount.quantize(CENT)
    if cents != amount:
        raise ValueError(f"not a whole number of cents: {amount}")
    return int(cents.scaleb(2))

def from_cents(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)

@settings(max_examples=100)
@given(st.integers(min_value=-10**12, max_value=10**12))
def test_cents_survive_a_round_trip(cents: int) -> None:
    assert to_cents(from_cents(cents)) == cents

@pytest.mark.parametrize(
    ("amount", "reason"),
    [("0.019", "whole number"), ("1000000000.00000000000000000001", "whole number"),
     ("NaN", "out of range"), ("sNaN", "out of range"), ("1e13", "out of range"), ("9e999990", "out of range")],
)
def test_an_amount_that_is_not_whole_cents_is_refused(amount: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        to_cents(Decimal(amount))
```

## Python cases of the writing-tests rules

- The expected value is a literal: `assert apply_discount(100, 0.2) == 80`, not `== price - price * 0.2`.
- An argument equal to its default goes: `check=False`, `text=False`, `encoding="utf-8"` on `.encode()`.
- Never assert the arguments a fake received (`calls == [...]`, `kwargs["check"] is False`). Build the case where the argument shows: `cwd=folder` by reading a file relative to the folder, `env=` by reading a variable, `errors="replace"` by bytes that are not UTF-8, `start_new_session=True` by `os.getsid(0) == os.getpid()` in the child.
- A parser of outside input gets a property over `st.binary()`, `st.text()`, or `st.recursive(...)` for nested data.
- A wait is bounded: `join(timeout=2)` for a 0.2 s idle, never 60 s.
- Every process a test starts is waited for: `Popen(...).wait()`.

## What the quality-gates test gate blocks

| Blocked | Do instead |
|---|---|
| `skip`, `skipif`, `xfail`, `importorskip`, `skipTest`, `expectedFailure`, also through aliases or `getattr` | Make the test pass |
| hypothesis `suppress_health_check` | Build valid input in the strategy; with `@given`, build the object inside the test or use a wider-scoped fixture, not a function-scoped one |
| hypothesis `max_examples` below 100 | Use an int literal of 100 or more |
| hypothesis `phases=` | Keep the default phases |
| hypothesis settings with `**options` | Pass each option by name |
| `parametrize` with an empty list | Give it cases |
| assert on a constant or tautology (`assert True`, `assert [1]`, `assert x == x`, `assert len(x) >= 0`) | Assert on the value the user sees |
| a test function with no check. Counted as checks: an `assert` on a non-constant; `pytest.raises`, `pytest.warns` or `pytest.fail` (with `pytest.raises`/`pytest.warns`, only when the body reads a value); a method call whose name starts with `assert` or `_assert` on any object (`self.assertEqual`, `mock.assert_called_once()`); a bare call to a helper named `assert*` or `_assert*` only when that helper itself performs one of these checks and is defined in the test module or imported from a module under `tests/`. Anything else is no check. | Assert on the result |

A blocked test that guards no behaviour is deleted instead, under "Prune redundant tests" of `writing-tests`. The skip, settings, parametrize and constant rules apply to every file under `tests/`, conftest included. The no-assertion rule applies to collected test functions in `test_*.py` or `*_test.py`.

## Large-volume tests

For volume, batching or performance work, test realistic data (the real batch size, thousands of rows). Mark the test so the default run leaves it out:

```python
@pytest.mark.slow
def test_import_stores_every_row():
    ...
```

Register the marker under `[tool.pytest.ini_options]` `markers`: the config guard treats `markers` as a neutral change, so you may add it. Run it with `pytest -m slow <test file>` whenever the change touches volume. Do not add `addopts = -m "not slow"` to leave it out of the default run: the config guard treats `addopts` as unknown and asks the developer first, so ask for that approval and wait for it. Until then the marked test runs in the default suite too. Assert on outcomes (every row stored), not elapsed time, unless the task is a timing budget.

## Before you stop, with quality-gates

The gate judges your tests at the stop. It reads the report every pytest run of the session writes, so piping the output through `tail` or `grep` changes nothing. When your last run came before your last Python edit, the gate runs the test files itself: the ones you changed, the ones that failed earlier and the ones of your last run. Four things must hold:

- No test that passed before your changes fails now. A failure that was already there before your changes is not yours and does not block.
- Every test that failed during the session passes, or is one the repository's own pytest configuration leaves out.
- Every test file you changed holds tests pytest collects.
- The lines you added to source files ran in a test. The gate reads the coverage of your last run and names the lines no test executed.

When no honest test can run a line you added, the stop gate names that line: end the reply with `path: rule: why it stays` for it, as the gate asks, and the next stop lets it through.

A run through unittest, tox or `make` that leaves no report is judged by its summary line, which must show "N passed" and no "N failed" or "N error".

## Configuration

Propose these settings to the developer; apply them only on their order, since the config guard
asks before an `addopts` change. They turn warnings into errors, so a deprecation fails the test
suite before the next release removes the API, and make typos in marker and option names fail too.
Run the suite with them once first, and list each third-party warning it raises as an `ignore`
entry by name:

```toml
[tool.pytest.ini_options]
addopts = ["--strict-markers", "--strict-config"]
filterwarnings = ["error"]
xfail_strict = true
```

## Sources

- https://docs.pytest.org/en/stable/how-to/assert.html ·
  https://docs.pytest.org/en/stable/how-to/parametrize.html
- https://docs.pytest.org/en/stable/reference/reference.html (`raises`, `RaisesGroup`, `warns`)
- https://docs.pytest.org/en/stable/how-to/fixtures.html ·
  https://docs.pytest.org/en/stable/how-to/monkeypatch.html
- https://docs.pytest.org/en/stable/how-to/capture-warnings.html
- https://docs.python.org/3.13/library/unittest.mock.html#autospeccing
- https://anyio.readthedocs.io/en/stable/testing.html · https://pytest-asyncio.readthedocs.io/
- https://hypothesis.readthedocs.io/
