import re
import tempfile
from pathlib import Path

import pytest

from quality_gates import duplicates as module
from quality_gates import tools
from quality_gates.duplicates import duplicates

BODY = "    total = start + step\n    values = [total, start, step]\n    return sorted(values)\n"
SPANNED = re.compile(r"DUPLICATE score=([0-9.]+)\n\s+(\S+):(\d+)-(\d+)\n\s+(\S+):(\d+)-(\d+)")
TOTAL = """def total(start, step):
    values = []
    for offset in range(start, step):
        values.append(offset * step + start)
    values.sort()
    return sum(values) + len(values)
"""
TOTAL_COPY = """def summed(first, gap):
    values = []
    for position in range(first, gap):
        values.append(position * gap + first)
    values.sort()
    return sum(values) + len(values)
"""
LABEL = """def label(name, count):
    words = []
    for index in range(count):
        words.append(f"{name}-{index}")
    words.reverse()
    joined = ",".join(words)
    return joined.upper() + str(count)
"""
LABEL_COPY = """def tag(title, times):
    parts = []
    for slot in range(times):
        parts.append(f"{title}-{slot}")
    parts.reverse()
    merged = ",".join(parts)
    return merged.upper() + str(times)
"""


def write(repository: Path, relative: str, head: str) -> Path:
    path = repository / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{head}\n{BODY}")
    return path


def report_pair(monkeypatch: pytest.MonkeyPatch, first: str, second: str) -> None:
    def dryer(tree: Path, *_: object) -> str:
        prefix = tree.resolve()
        return f"DUPLICATE score=0.95\n    {prefix}/{first}:1-4\n    {prefix}/{second}:1-4\n"

    monkeypatch.setattr(module.tools, "dryer", dryer)


def found(path: Path) -> list[str]:
    return [violation.rule for violation in duplicates({path: frozenset({1, 2, 3, 4})})]


def test_two_copies_of_a_function_are_a_duplicate(repository: Path, monkeypatch: pytest.MonkeyPatch):
    changed = write(repository, "src/a.py", "def total(start, step):")
    write(repository, "src/b.py", "def summed(start, step):")
    report_pair(monkeypatch, "src/a.py", "src/b.py")
    assert found(changed) == ["duplicate"]


@pytest.mark.parametrize(
    ("first_head", "second_head"),
    [
        pytest.param(
            "def total(start, step):",
            "async def total(start, step):",
            id="test_a_sync_function_and_its_async_twin_are_not_a_duplicate",
        ),
        pytest.param(
            "def __eq__(start, step):",
            "def __eq__(start, step):",
            id="test_protocol_methods_are_not_a_duplicate",
        ),
    ],
)
def test_same_name_pairs_that_are_not_a_duplicate(
    repository: Path, monkeypatch: pytest.MonkeyPatch, first_head: str, second_head: str
) -> None:
    changed = write(repository, "src/a.py", first_head)
    write(repository, "src/b.py", second_head)
    report_pair(monkeypatch, "src/a.py", "src/b.py")
    assert found(changed) == []


def test_copies_in_separate_packages_are_not_a_duplicate(repository: Path, monkeypatch: pytest.MonkeyPatch):
    changed = write(repository, "skills/one/scripts/a.py", "def total(start, step):")
    write(repository, "skills/two/scripts/a.py", "def total(start, step):")
    for name in ("one", "two"):
        (repository / "skills" / name / "SKILL.md").write_text("---\nname: x\n---\n")
    report_pair(monkeypatch, "skills/one/scripts/a.py", "skills/two/scripts/a.py")
    assert found(changed) == []


def test_no_violation_when_dryer_cannot_run(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changed = write(repository, "src/a.py", "def total(start, step):")
    monkeypatch.setattr(module.tools, "dryer", lambda *_: None)
    assert duplicates({changed: frozenset({1, 2, 3, 4})}) == []


def test_dryer_is_not_run_when_no_function_is_touched(repository: Path, monkeypatch: pytest.MonkeyPatch):
    changed = write(repository, "src/a.py", "def total(start, step):")
    write(repository, "src/b.py", "def summed(start, step):")
    report_pair(monkeypatch, "src/a.py", "src/b.py")
    assert duplicates({changed: frozenset({50})}) == []


def overlaps(path: str, start: int, end: int, spans: list[list]) -> bool:
    return any(name == path and first <= end and start <= last for name, first, last in spans)


def test_script_pairs_match_the_cli_pairs_that_touch_a_span(tmp_path: Path):
    tree = tmp_path / "tree"
    files = {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY, "src/c.py": LABEL, "src/d.py": LABEL_COPY}
    for name, text in files.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text, encoding="utf-8")
    spans = [["src/a.py", 1, TOTAL.count("\n")]]
    metrics = tmp_path / "metrics"
    metrics.mkdir()
    prefix = f"{tree.resolve()}/"
    cli = tools._run(
        ["--from", tools.DRYER, "--with", tools.LANGUAGE_PACK, "dryer", "--root", str(metrics), "-s", str(tree), "--threshold", "0.8", "--min-lines", "6"],
        cwd=metrics,
        timeout=tools.DRYER_TIMEOUT,
    )
    assert cli is not None
    assert cli.returncode == 0
    rows = [
        (score, first.removeprefix(prefix), int(a), int(b), second.removeprefix(prefix), int(c), int(d))
        for score, first, a, b, second, c, d in SPANNED.findall(cli.stdout)
    ]
    assert ("src/c.py", 1, "src/d.py", 1) in [(row[1], row[2], row[4], row[5]) for row in rows]
    expected = {
        (score, f"{p}:{a}", f"{q}:{c}")
        for score, p, a, b, q, c, d in rows
        if overlaps(p, a, b, spans) or overlaps(q, c, d, spans)
    }
    report = tools.dryer(tree, spans, 0.8, 6, tmp_path / "cache")
    assert report is not None
    actual = {(score, f"{p}:{a}", f"{q}:{c}") for score, p, a, _, q, c, _ in SPANNED.findall(report)}
    assert expected
    assert actual == expected


DISCOUNT_TEST = """def test_discount_is_applied_to_total(client, catalog):
    order = client.open_order(catalog.first())
    order.add_item(catalog.second(), quantity=3)
    order.apply_discount(percent=10)
    total = order.total()
    receipt = order.receipt()
    assert total == 27
    assert receipt.lines == 2
"""
REFUND_TEST = """def test_refund_is_applied_to_total(client, catalog):
    order = client.open_order(catalog.first())
    order.add_item(catalog.second(), quantity=3)
    order.apply_discount(percent=10)
    total = order.total()
    receipt = order.receipt()
    assert total == 27
    assert receipt.lines == 2
"""
PRINTED_REFUND_TEST = """def test_refund_is_applied_to_total(client, catalog):
    order = client.open_order(catalog.first())
    order.add_item(catalog.second(), quantity=3)
    order.apply_discount(percent=10)
    total = order.total()
    receipt = order.receipt()
    print(receipt)
    assert total == 27
    assert receipt.lines == 2
"""
TWO_FUNCTIONS = """def total(start, step):
    values = [start, step]
    return sorted(values)


def other(value):
    return value
"""


def put(repository: Path, relative: str, text: str) -> Path:
    path = repository / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_test_functions_scored_at_point_nine_or_more_are_a_duplicate(repository: Path):
    changed = put(repository, "tests/test_orders.py", DISCOUNT_TEST)
    put(repository, "tests/test_refunds.py", REFUND_TEST)
    assert found(changed) == ["duplicate"]


def test_test_functions_scored_between_point_eight_and_point_nine_are_not_a_duplicate(repository: Path):
    changed = put(repository, "tests/test_orders.py", DISCOUNT_TEST)
    put(repository, "tests/test_refunds.py", PRINTED_REFUND_TEST)
    assert found(changed) == []


def test_the_same_pair_in_source_code_between_point_eight_and_point_nine_is_a_duplicate(repository: Path):
    changed = put(repository, "src/orders.py", DISCOUNT_TEST)
    put(repository, "src/refunds.py", PRINTED_REFUND_TEST)
    assert found(changed) == ["duplicate"]


def test_a_source_duplicate_is_found_when_the_temp_folder_is_under_a_tests_folder(
    repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    folder = tmp_path / "tests" / "tmp"
    folder.mkdir(parents=True)
    monkeypatch.setenv("TMPDIR", str(folder))
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    changed = put(repository, "src/orders.py", DISCOUNT_TEST)
    put(repository, "src/refunds.py", REFUND_TEST)
    assert found(changed) == ["duplicate"]


def test_only_the_touched_function_is_reported_when_dryer_reports_two_pairs(
    repository: Path, monkeypatch: pytest.MonkeyPatch
):
    changed = put(repository, "src/a.py", TWO_FUNCTIONS)
    write(repository, "src/b.py", "def summed(start, step):")

    def dryer(tree: Path, *_: object) -> str:
        prefix = tree.resolve()
        return (
            f"DUPLICATE score=0.95\n    {prefix}/src/a.py:1-3\n    {prefix}/src/b.py:1-4\n"
            f"DUPLICATE score=0.95\n    {prefix}/src/a.py:5-6\n    {prefix}/src/b.py:1-4\n"
        )

    monkeypatch.setattr(module.tools, "dryer", dryer)
    [violation] = duplicates({changed: frozenset({2})})
    assert (violation.anchor, violation.message) == (
        "total",
        f"near-copies 1 function; closest: src/b.py:1 summed (0.95): {ADVICE}",
    )


ADVICE = module.ADVICE


def report_scored(monkeypatch: pytest.MonkeyPatch, touched: str, others: dict[str, float]) -> None:
    def dryer(tree: Path, *_: object) -> str:
        prefix = tree.resolve()
        return "".join(
            f"DUPLICATE score={score:.2f}\n    {prefix}/{touched}:1-4\n    {prefix}/{name}:1-4\n"
            for name, score in others.items()
        )

    monkeypatch.setattr(module.tools, "dryer", dryer)


def test_a_touched_function_gets_one_violation_naming_its_three_closest_copies(
    repository: Path, monkeypatch: pytest.MonkeyPatch
):
    changed = write(repository, "src/a.py", "def total(start, step):")
    for name in "bcdef":
        write(repository, f"src/{name}.py", f"def compute_{name}(start, step):")
    report_scored(monkeypatch, "src/a.py", {"src/b.py": 0.91, "src/c.py": 0.95, "src/d.py": 1.00, "src/e.py": 0.85, "src/f.py": 0.88})
    assert [(violation.path, violation.line, violation.rule, violation.anchor, violation.message)
        for violation in duplicates({changed: frozenset({1, 2, 3, 4})})] == [
        (
            str(changed),
            1,
            "duplicate",
            "total",
            "near-copies 5 functions; closest: src/d.py:1 compute_d (1.00), src/c.py:1 compute_c (0.95), "
            f"src/b.py:1 compute_b (0.91), and 2 more: {ADVICE}",
        )
    ]


def test_two_closest_copies_are_all_named_without_a_more_clause(repository: Path, monkeypatch: pytest.MonkeyPatch):
    changed = write(repository, "src/a.py", "def total(start, step):")
    for name in "bc":
        write(repository, f"src/{name}.py", f"def compute_{name}(start, step):")
    report_scored(monkeypatch, "src/a.py", {"src/b.py": 0.91, "src/c.py": 0.95})
    assert [violation.message for violation in duplicates({changed: frozenset({1, 2, 3, 4})})] == [
        f"near-copies 2 functions; closest: src/c.py:1 compute_c (0.95), src/b.py:1 compute_b (0.91): {ADVICE}"
    ]


def test_when_both_sides_are_touched_each_gets_its_own_violation_naming_the_other(
    repository: Path, monkeypatch: pytest.MonkeyPatch
):
    first = write(repository, "src/a.py", "def total(start, step):")
    second = write(repository, "src/b.py", "def summed(start, step):")
    report_scored(monkeypatch, "src/a.py", {"src/b.py": 0.95})
    lines = frozenset({1, 2, 3, 4})
    assert sorted((violation.path, violation.anchor, violation.message) for violation in duplicates({first: lines, second: lines})) == [
        (str(first), "total", f"near-copies 1 function; closest: src/b.py:1 summed (0.95): {ADVICE}"),
        (str(second), "summed", f"near-copies 1 function; closest: src/a.py:1 total (0.95): {ADVICE}"),
    ]


def test_a_copied_test_is_told_to_merge_into_a_parametrized_test(repository: Path, monkeypatch: pytest.MonkeyPatch):
    changed = write(repository, "tests/test_a.py", "def test_total(start, step):")
    write(repository, "tests/test_b.py", "def test_compute(start, step):")
    report_scored(monkeypatch, "tests/test_a.py", {"tests/test_b.py": 0.95})
    [violation] = duplicates({changed: frozenset({1, 2, 3, 4})})
    assert violation.message.endswith(module.TEST_ADVICE)
