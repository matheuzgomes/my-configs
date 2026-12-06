from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.cognitive import cognitive
from quality_gates.lint import lint

NESTED = (
    "def tangled(a, b, c):\n"
    "    if a:\n"
    "        if b:\n"
    "            if c:\n"
    "                for x in range(3):\n"
    "                    if x:\n"
    "                        a -= 1\n"
    "    return a\n"
)
LONG = "def long(a):\n    total = a\n" + "".join(f"    total += {n}\n" for n in range(1, 51)) + "    return total\n"


def run(gate, path: Path, before: str, after: str):
    path.write_text(after, encoding="utf-8")
    return [(violation.rule, violation.anchor) for violation in gate(path, before, after, source.changed_lines(before, after))]


def test_a_new_function_over_the_limit_is_blocked(repository: Path):
    assert run(cognitive, repository / "src" / "m.py", "", NESTED) == [("cognitive-complexity", "tangled")]


def test_a_legacy_function_over_the_limit_passes_until_it_worsens(repository: Path):
    path = repository / "src" / "m.py"
    renamed = NESTED.replace("    return a\n", "    a += 1\n    return a\n")
    worse = NESTED.replace("                        a -= 1\n", "                        a -= 1\n                        if b:\n                            b -= 1\n")
    assert run(cognitive, path, NESTED, renamed) == []
    assert run(cognitive, path, NESTED, worse) == [("cognitive-complexity", "tangled")]


def test_the_repository_limit_applies_when_it_is_stricter(repository: Path):
    (repository / "pyproject.toml").write_text("[tool.complexipy]\nmax-complexity-allowed = 2\n", encoding="utf-8")
    small = "def small(a, b):\n    if a:\n        if b:\n            return 1\n    return 0\n"
    assert run(cognitive, repository / "src" / "m.py", "", small) == [("cognitive-complexity", "small")]


def test_lint_reports_only_the_changed_lines(repository: Path):
    before = "def f(x):\n    return x > 7\n"
    after = before + "\n\ndef g(y):\n    return y > 9\n"
    assert run(lint, repository / "src" / "m.py", before, after) == [("PLR2004", "return y > 9")]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param('PASSWORD_RATE_LIMITED = "AGG_ACCOUNT_0302"', [], id="an error code is not a password"),
        pytest.param("TOKEN_KIND: str = 'REFRESH_TOKEN'", [], id="an annotated code is not a password"),
        pytest.param('PASSWORD = "hunter2-Tr0ub4dor"', [("S105", 'PASSWORD = "hunter2-Tr0ub4dor"')], id="a literal password is reported"),
        pytest.param('SECRET = "ADMIN"', [("S105", 'SECRET = "ADMIN"')], id="one upper word is reported"),
    ],
)
def test_a_secret_named_constant_is_reported_unless_its_value_is_a_code(repository: Path, line: str, expected: list[tuple[str, str]]):
    assert run(lint, repository / "src" / "m.py", "", line + "\n") == expected


def test_a_function_level_finding_counts_only_when_the_function_gains_it(repository: Path):
    path = repository / "src" / "m.py"
    grown = LONG.replace("    return total\n", "    total += 51\n    return total\n")
    assert run(lint, path, LONG, grown) == []
    short = LONG.replace("    total += 49\n", "")
    assert run(lint, path, short, LONG) == [("PLR0915", "long")]


def test_the_repository_config_adds_its_own_rules(repository: Path):
    (repository / "ruff.toml").write_text('[lint]\nselect = ["E501"]\n', encoding="utf-8")
    after = f"VALUE = '{'x' * 100}'\n"
    assert run(lint, repository / "src" / "m.py", "", after) == [("E501", after.strip())]


def test_a_test_file_keeps_the_test_exemptions(repository: Path):
    (repository / "tests").mkdir()
    after = "def test_value():\n    assert compute() == 42\n"
    assert run(lint, repository / "tests" / "test_m.py", "", after) == [("F821", "assert compute() == 42")]


def test_an_unused_argument_is_a_finding_in_source_but_not_in_tests(repository: Path):
    (repository / "tests").mkdir()
    after = "def value():\n    return 1\n\n\ndef test_value(fixture):\n    assert value() == 1\n"
    assert run(lint, repository / "tests" / "test_m.py", "", after) == []
    assert run(lint, repository / "src" / "m.py", "", after) == [("ARG001", "def test_value(fixture):")]
