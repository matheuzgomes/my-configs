import ast
from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.integrity import _has_effect, _line_text, integrity
from quality_gates.violation import Violation

TEST = "tests/test_mod.py"
SELF = "tests/test_self.py"
IMPORT_HELPER = "from tests.test_self import assert_ok\n\n\n"
HELPER_MODULE = "def assert_ok(value: int) -> None:\n    assert value == 1\n"
NO_ASSERTION_RULE = "test-no-assertion"
NO_ASSERTION = "test has no assertion: assert on what the user sees, or delete the test"
SKIP_RULE = "test-skip"
SKIP_MESSAGE = "pytest skip or xfail is not allowed: make the test pass, or delete it"
SETTINGS_RULE = "test-hypothesis-settings"
SUPPRESSION = "hypothesis health-check suppression is not allowed: fix what the check reports"
PHASES = "hypothesis phases can skip the checks: keep the default phases"
FEW_EXAMPLES = "hypothesis max_examples below 100 is not allowed: use an int literal of 100 or more"
UNPACKED = "hypothesis settings with unpacked options cannot be checked: pass each option by name"
SETTINGS_TEMPLATE = (
    "from hypothesis import HealthCheck, Phase, given, settings\n"
    "from hypothesis import strategies as st\n\n\n"
    "{decorator}\n"
    "@given(st.integers())\n"
    "def test_a(x: int) -> None:\n"
    "    assert isinstance(x, int)\n"
)


def _integrity(repository: Path, before: str, after: str, name: str = TEST) -> list[Violation]:
    return integrity(repository / name, before, after, source.changed_lines(before, after))


def _write_helper(repository: Path) -> None:
    (repository / "tests").mkdir(exist_ok=True)
    (repository / SELF).write_text(HELPER_MODULE, encoding="utf-8")


@pytest.mark.parametrize(
    ("after", "line", "rule", "message", "anchor"),
    [
        ("def test_a() -> None:\n    total: int = 1\n", 1, NO_ASSERTION_RULE, NO_ASSERTION, "test_a"),
        (
            "import pytest\n\n\n@pytest.mark.skip\ndef test_a() -> None:\n    assert f()\n",
            4,
            SKIP_RULE,
            SKIP_MESSAGE,
            "@pytest.mark.skip",
        ),
    ],
    ids=["no-assertion", "skip"],
)
def test_a_finding_is_reported_with_its_whole_violation(
    repository: Path, after: str, line: int, rule: str, message: str, anchor: str
) -> None:
    assert _integrity(repository, "", after) == [Violation(str(repository / TEST), line, rule, message, anchor)]


def test_a_finding_on_a_line_the_session_did_not_change_is_not_reported(repository: Path) -> None:
    before = "import pytest\n\n\n@pytest.mark.skip\ndef test_a() -> None:\n    assert f()\n"
    after = before + "\n\ndef test_b() -> None:\n    assert g()\n"

    assert _integrity(repository, before, after) == []


@pytest.mark.parametrize(
    ("decorator", "message"),
    [
        ("@settings(suppress_health_check=[HealthCheck.too_slow])", SUPPRESSION),
        ("@settings(phases=[Phase.generate])", PHASES),
        ("@settings(max_examples=10)", FEW_EXAMPLES),
        ("@settings(**options)", UNPACKED),
    ],
)
def test_a_hypothesis_setting_that_weakens_the_check_is_reported_with_its_message(
    repository: Path, decorator: str, message: str
) -> None:
    after = SETTINGS_TEMPLATE.format(decorator=decorator)

    assert _integrity(repository, "", after) == [Violation(str(repository / TEST), 5, SETTINGS_RULE, message, decorator)]


def test_an_assert_helper_imported_from_its_own_module_is_not_followed(repository: Path) -> None:
    _write_helper(repository)
    after = IMPORT_HELPER + "def test_a() -> None:\n    assert_ok(1)\n"

    assert _integrity(repository, "", after, SELF) == [
        Violation(str(repository / SELF), 4, NO_ASSERTION_RULE, NO_ASSERTION, "test_a")
    ]


def test_a_test_that_already_lacked_its_checker_before_the_edit_is_not_reported(repository: Path) -> None:
    _write_helper(repository)
    before = IMPORT_HELPER + "def test_a() -> None:\n    assert_ok(1)\n"
    after = IMPORT_HELPER + "def test_a() -> None:\n    assert_ok(2)\n"

    assert _integrity(repository, before, after, SELF) == []


@pytest.mark.parametrize("context", ["lock", "make_lock()"])
def test_a_with_block_that_is_not_a_pytest_context_does_not_count_as_a_check(repository: Path, context: str) -> None:
    after = f"def test_a() -> None:\n    with {context}:\n        print(1)\n"

    assert _integrity(repository, "", after) == [
        Violation(str(repository / TEST), 1, NO_ASSERTION_RULE, NO_ASSERTION, "test_a")
    ]


def test_a_pytest_fail_counts_as_a_check(repository: Path) -> None:
    after = "import pytest\n\n\ndef test_a() -> None:\n    pytest.fail('reached')\n"

    assert _integrity(repository, "", after) == []


@pytest.mark.parametrize(("expression", "expected"), [("f()", True), ("x", False)])
def test_an_expression_with_a_call_has_an_effect(expression: str, *, expected: bool) -> None:
    assert _has_effect(ast.parse(expression, mode="eval").body) is expected


@pytest.mark.parametrize(
    ("lines", "line", "expected"),
    [
        (["  x = 1  "], 1, "x = 1"),
        (["a", "b"], 2, "b"),
        (["a"], 0, "0"),
        (["a"], 5, "5"),
    ],
)
def test_a_line_text_is_the_stripped_line_or_its_number_when_there_is_none(
    lines: list[str], line: int, expected: str
) -> None:
    assert _line_text(lines, line) == expected
