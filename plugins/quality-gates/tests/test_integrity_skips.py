from pathlib import Path

import pytest

from quality_gates import source
from quality_gates.integrity import integrity

SKIP_MESSAGE = "pytest skip or xfail is not allowed: make the test pass, or delete it"
EMPTY_MESSAGE = "an empty parametrize list runs no case: give it cases, or delete the test"
NO_ASSERTION_MESSAGE = "test has no assertion: assert on what the user sees, or delete the test"

PARAMETRIZE_TEMPLATE = "import pytest\n\n\n@pytest.mark.parametrize({args})\ndef test_a(x: int) -> None:\n    assert x == answer\n"


def _findings(repository: Path, name: str, text: str) -> list[tuple[int, str, str]]:
    violations = integrity(repository / name, "", text, source.changed_lines("", text))
    return sorted((violation.line, violation.rule, violation.message) for violation in violations)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param("getattr(pytest, 'skip')('x')", id="getattr-pytest-skip"),
        pytest.param("getattr(pytest.mark, 'skip')(reason='x')", id="getattr-pytest-mark-skip"),
    ],
)
def test_a_skip_reached_through_getattr_is_reported_with_its_message(repository: Path, call: str) -> None:
    text = f"import pytest\n\n\ndef test_a() -> None:\n    {call}\n    assert answer == 42\n"

    assert _findings(repository, "tests/test_mod.py", text) == [(5, "test-skip", SKIP_MESSAGE)]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    getattr(pytest, 'other')('x')\n    assert answer == 42\n",
            id="test_a_getattr_that_does_not_name_a_skip_is_not_reported-getattr-other-name",
        ),
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    helper(pytest, 'skip')('x')\n    assert answer == 42\n",
            id="test_a_getattr_that_does_not_name_a_skip_is_not_reported-other-function-with-skip-argument",
        ),
        pytest.param(
            "import pytest\n\n\ndef test_a() -> None:\n    getattr(pytest)\n    assert answer == 42\n",
            id="test_a_getattr_that_does_not_name_a_skip_is_not_reported-getattr-without-a-name",
        ),
        pytest.param(
            "import pytest\n\n\n@pytest.fixture\ndef test_setup() -> int:\n    total: int = 1\n    return total\n",
            id="test_a_fixture_named_like_a_test_is_not_collected-without-parentheses",
        ),
        pytest.param(
            "import pytest\n\n\n@pytest.fixture()\ndef test_setup() -> int:\n    total: int = 1\n    return total\n",
            id="test_a_fixture_named_like_a_test_is_not_collected-with-parentheses",
        ),
    ],
)
def test_a_getattr_that_names_no_skip_or_a_fixture_yields_no_finding(repository: Path, text: str) -> None:
    assert _findings(repository, "tests/test_mod.py", text) == []


@pytest.mark.parametrize(
    "cases",
    [
        pytest.param("[]", id="empty-list"),
        pytest.param("()", id="empty-tuple"),
        pytest.param("argvalues=[]", id="keyword-empty-list"),
        pytest.param("argvalues=()", id="keyword-empty-tuple"),
    ],
)
def test_an_empty_parametrize_is_reported_with_its_message(repository: Path, cases: str) -> None:
    text = PARAMETRIZE_TEMPLATE.format(args=f"'x', {cases}")

    assert _findings(repository, "tests/test_mod.py", text) == [(4, "test-empty-parametrize", EMPTY_MESSAGE)]


@pytest.mark.parametrize(
    "args",
    [
        pytest.param("'x', [1]", id="list-with-a-case"),
        pytest.param("'x', (1,)", id="tuple-with-a-case"),
        pytest.param("'x', argvalues=[1]", id="keyword-with-a-case"),
        pytest.param("'x', [1], ids=[]", id="empty-ids-keyword"),
        pytest.param("'x', CASES", id="cases-from-a-name"),
        pytest.param("'x'", id="single-argument"),
    ],
)
def test_a_parametrize_with_cases_that_run_is_not_reported(repository: Path, args: str) -> None:
    text = PARAMETRIZE_TEMPLATE.format(args=args)

    assert _findings(repository, "tests/test_mod.py", text) == []


def test_a_test_with_a_decorator_that_is_not_a_fixture_is_collected(repository: Path) -> None:
    text = "import pytest\n\n\n@pytest.mark.usefixtures('tmp_path')\ndef test_a() -> None:\n    total: int = 1\n"

    assert _findings(repository, "tests/test_mod.py", text) == [(5, "test-no-assertion", NO_ASSERTION_MESSAGE)]


@pytest.mark.parametrize(
    "decorator",
    [
        pytest.param("", id="undecorated"),
        pytest.param("    @pytest.mark.usefixtures('tmp_path')\n", id="decorated"),
    ],
)
def test_a_test_method_in_a_test_class_is_collected(repository: Path, decorator: str) -> None:
    text = f"import pytest\n\n\nclass TestA:\n{decorator}    def test_a(self) -> None:\n        total: int = 1\n"
    head = 6 if decorator else 5

    assert _findings(repository, "tests/test_mod.py", text) == [(head, "test-no-assertion", NO_ASSERTION_MESSAGE)]


def test_a_function_that_is_not_a_test_is_not_collected(repository: Path) -> None:
    text = "def helper() -> None:\n    total: int = 1\n"

    assert _findings(repository, "tests/test_mod.py", text) == []
