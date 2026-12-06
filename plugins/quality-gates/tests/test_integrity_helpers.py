from pathlib import Path

import pytest

from tests.test_integrity import _run

ASSERT_VALUE = "def assert_value(value: int) -> None:\n    assert value == 42\n"
PLAIN_HELPER = "def assert_plain(value: int) -> None:\n    str(value)\n"


def _helper(repository: Path, name: str, text: str) -> None:
    path = repository / "tests" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_helper_that_asserts_nothing_does_not_count(repository: Path) -> None:
    text = f"{PLAIN_HELPER}\n\ndef test_a() -> None:\n    assert_plain(1)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(5, "test-no-assertion")]


@pytest.mark.parametrize(
    "text",
    [
        "def assert_leaf(value: int) -> None:\n    assert value == 1\n\n\n"
        "def assert_mid(value: int) -> None:\n    assert_leaf(value)\n\n\n"
        "def assert_top(value: int) -> None:\n    assert_mid(value)\n\n\n"
        "def test_a() -> None:\n    assert_top(1)\n",
        "def assert_a(value: int) -> None:\n    assert value == 42\n\n\n"
        "def assert_b(value: int) -> None:\n    assert_a(value)\n\n\n"
        "def test_x() -> None:\n    assert_a(42)\n\n\n"
        "def test_y() -> None:\n    assert_b(42)\n",
    ],
    ids=["chain-of-three", "first-checker-kept-after-the-second-round"],
)
def test_assert_helpers_reached_through_other_helpers_count_as_checks(repository: Path, text: str) -> None:
    assert _run(repository, "tests/test_mod.py", text) == []


def test_a_test_calling_only_a_non_asserting_helper_is_reported_beside_a_checking_one(repository: Path) -> None:
    text = f"{ASSERT_VALUE}\n\n{PLAIN_HELPER}\n\ndef test_a() -> None:\n    assert_value(42)\n\n\ndef test_b() -> None:\n    assert_plain(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(13, "test-no-assertion")]


def test_helpers_that_import_each_other_terminate_and_count_as_checks(repository: Path) -> None:
    _helper(repository, "helpers_a.py", "from helpers_b import assert_b\n\n\ndef assert_a(value: int) -> None:\n    assert value == 1\n")
    _helper(repository, "helpers_b.py", "from helpers_a import assert_a\n\n\ndef assert_b(value: int) -> None:\n    assert value == 2\n")
    text = "from helpers_a import assert_a\n\n\ndef test_a() -> None:\n    assert_a(1)\n"

    assert _run(repository, "tests/test_mod.py", text) == []


@pytest.mark.parametrize(
    ("helper", "import_line"),
    [
        ("pkg/helpers.py", "from pkg.helpers import assert_thing"),
        ("pkg/__init__.py", "from pkg import assert_thing"),
    ],
)
def test_an_assert_helper_imported_from_a_package_counts_as_a_check(repository: Path, helper: str, import_line: str) -> None:
    _helper(repository, helper, "def assert_thing(value: int) -> None:\n    assert value == 42\n")
    text = f"{import_line}\n\n\ndef test_a() -> None:\n    assert_thing(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == []


def test_an_assert_helper_imported_from_a_missing_module_is_reported(repository: Path) -> None:
    text = "from missing_helpers import assert_thing\n\n\ndef test_a() -> None:\n    assert_thing(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(4, "test-no-assertion")]


def test_an_assert_helper_in_a_file_that_is_not_utf8_is_reported(repository: Path) -> None:
    (repository / "tests").mkdir(exist_ok=True)
    (repository / "tests" / "helpers_bad.py").write_bytes(b"def assert_thing(value):\n    assert value == 42\n\xff\n")
    text = "from helpers_bad import assert_thing\n\n\ndef test_a() -> None:\n    assert_thing(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(4, "test-no-assertion")]


def test_a_name_re_exported_under_another_name_is_not_a_check(repository: Path) -> None:
    _helper(repository, "helpers_a.py", ASSERT_VALUE)
    _helper(repository, "helpers_r.py", "from helpers_a import assert_value as check\n")
    text = "from helpers_r import check\n\n\ndef test_a() -> None:\n    check(42)\n"

    assert _run(repository, "tests/test_mod.py", text) == [(4, "test-no-assertion")]
