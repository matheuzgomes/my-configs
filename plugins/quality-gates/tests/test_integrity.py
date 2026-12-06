from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.integrity import integrity

SETTINGS_TEMPLATE = (
    "from hypothesis import HealthCheck, Phase, given, settings\n"
    "from hypothesis import strategies as st\n\n\n"
    "{decorator}\n"
    "@given(st.integers())\n"
    "def test_a(x: int) -> None:\n"
    "    assert isinstance(x, int)\n"
)


def _run(repository: Path, name: str, text: str, before: str = "") -> list[tuple[int, str]]:
    violations = integrity(repository / name, before, text, source.changed_lines(before, text))
    return sorted((violation.line, violation.rule) for violation in violations)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        pytest.param(
            "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_a() -> None:\n    assert answer == 42\n",
            4,
            id="skip-decorator",
        ),
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    pytest.skip('x')\n    assert answer == 42\n",
            5,
            id="pytest-skip-call",
        ),
        pytest.param(
            "import pytest as pt\n\n\n@pt.mark.skip\ndef test_a() -> None:\n    assert answer == 42\n",
            4,
            id="aliased-skip",
        ),
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    getattr(pytest, 'skip')('x')\n    assert answer == 42\n",
            5,
            id="getattr-skip",
        ),
        pytest.param(
            "import unittest\n\n\nclass TestA(unittest.TestCase):\n"
            "    def test_a(self) -> None:\n        self.skipTest('x')\n        self.assertEqual(answer, 42)\n",
            6,
            id="self-skip-test",
        ),
    ],
)
def test_a_skip_is_reported_on_its_line(repository: Path, text: str, line: int) -> None:
    assert _run(repository, "tests/test_mod.py", text) == [(line, "test-skip")]


@pytest.mark.parametrize(
    "decorator",
    [
        pytest.param("@settings(suppress_health_check=[HealthCheck.too_slow])", id="suppression"),
        pytest.param("@settings(max_examples=10)", id="few-examples"),
        pytest.param("@settings(phases=[Phase.generate])", id="phases"),
        pytest.param("@settings(**OPTIONS)", id="unpacked-options"),
    ],
)
def test_a_hypothesis_setting_that_weakens_the_check_is_reported(repository: Path, decorator: str) -> None:
    text = SETTINGS_TEMPLATE.format(decorator=decorator)

    assert _run(repository, "tests/test_prop.py", text) == [(5, "test-hypothesis-settings")]


def test_a_hypothesis_setting_that_keeps_the_check_passes(repository: Path) -> None:
    text = SETTINGS_TEMPLATE.format(decorator="@settings(max_examples=100)")

    assert _run(repository, "tests/test_prop.py", text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "import pytest\n\n\n@pytest.mark.parametrize('x', [])\ndef test_a(x: int) -> None:\n    assert x == answer\n",
            [(4, "test-empty-parametrize")],
            id="test_an_empty_parametrize_list_is_reported",
        ),
        pytest.param(
            "def test_a() -> None:\n    total: int = 1\n",
            [(1, "test-no-assertion")],
            id="test_a_test_with_no_assertion_is_reported_at_its_def",
        ),
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    with pytest.raises(ValueError):\n        pass\n",
            [(4, "test-no-assertion")],
            id="test_a_pytest_raises_block_that_reads_nothing_does_not_count",
        ),
    ],
)
def test_a_test_without_a_real_check_is_reported_on_its_line(
    repository: Path, text: str, expected: list[tuple[int, str]]
) -> None:
    assert _run(repository, "tests/test_mod.py", text) == expected


def test_an_assert_on_a_constant_is_reported_with_the_missing_assertion(repository: Path) -> None:
    text = "def test_a() -> None:\n    assert True\n"

    assert _run(repository, "tests/test_mod.py", text) == [(1, "test-no-assertion"), (2, "test-constant-assert")]


def test_a_finding_on_an_unchanged_line_is_not_reported(repository: Path) -> None:
    before = "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_a() -> None:\n    assert answer == 42\n"
    after = before + "\n\ndef test_b() -> None:\n    assert answer == 1\n"

    assert _run(repository, "tests/test_mod.py", after, before) == []


def test_a_test_that_lacked_an_assertion_before_and_is_edited_is_not_reported(repository: Path) -> None:
    before = "def test_a() -> None:\n    total: int = 1\n"
    after = "def test_a() -> None:\n    total: int = 2\n"

    assert _run(repository, "tests/test_mod.py", after, before) == []


@pytest.mark.parametrize(
    ("name", "text"),
    [
        pytest.param(
            "src/mod.py",
            "import pytest\n\n\ndef helper() -> None:\n    pytest.skip('x')\n",
            id="test_a_file_outside_the_test_layout_is_ignored",
        ),
        pytest.param(
            "tests/test_mod.py",
            "def test_a(:\n    pytest.skip('x')\n",
            id="test_a_test_file_that_does_not_parse_yields_nothing",
        ),
        pytest.param(
            "tests/test_mod.py",
            "def assert_value(value: int) -> None:\n    assert value == 42\n\n\n"
            "def test_a() -> None:\n    assert_value(42)\n",
            id="test_an_assert_helper_defined_in_the_same_module_counts_as_a_check",
        ),
        pytest.param(
            "tests/test_mod.py",
            "import pytest\n\n\ndef test_a() -> None:\n    with pytest.raises(ValueError):\n        int('x')\n",
            id="test_a_pytest_raises_block_that_reads_a_value_counts_as_a_check",
        ),
    ],
)
def test_a_file_or_check_that_holds_yields_no_finding(repository: Path, name: str, text: str) -> None:
    assert _run(repository, name, text) == []


def test_an_assert_helper_imported_from_tests_helpers_counts_as_a_check(repository: Path) -> None:
    (repository / "tests").mkdir(exist_ok=True)
    (repository / "tests" / "helpers.py").write_text("def assert_thing(value: int) -> None:\n    assert value == 42\n")
    text = "from helpers import assert_thing\n\n\ndef test_a() -> None:\n    assert_thing(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == []


def test_an_imported_helper_that_asserts_nothing_does_not_count(repository: Path) -> None:
    (repository / "tests").mkdir(exist_ok=True)
    (repository / "tests" / "helpers.py").write_text("def assert_thing(value: int) -> None:\n    return None\n")
    text = "from helpers import assert_thing\n\n\ndef test_a() -> None:\n    assert_thing(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(4, "test-no-assertion")]


