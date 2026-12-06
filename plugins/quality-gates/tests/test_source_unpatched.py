from pathlib import PurePath

import pytest

from quality_gates.source import is_test, unpatched


def test_two_hunks_are_undone_from_the_last_one_to_the_first() -> None:
    hunks = [
        {"newStart": 1, "newLines": 1, "lines": ["-p", "-q", "+x"]},
        {"newStart": 3, "newLines": 1, "lines": ["-y", "+Y"]},
    ]

    assert unpatched("x\nm\nY\n", hunks) == "p\nq\nm\ny\n"


@pytest.mark.parametrize(
    ("text", "lines", "expected"),
    [
        pytest.param(
            "a\nc\n",
            [{"newStart": 1, "newLines": 0, "lines": ["-b"]}],
            "a\nb\nc\n",
            id="test_a_pure_deletion_is_put_back_after_its_line",
        ),
        pytest.param(
            "a\nB\n",
            [{"newStart": 1, "newLines": 2, "lines": [" a", "-b", "+B", "Xq"]}],
            "a\nb\n",
            id="test_a_line_without_a_diff_prefix_is_left_out_of_both_sides",
        ),
        pytest.param(
            "x\n",
            [{"newStart": 1, "newLines": 1, "lines": ["+x"]}],
            "",
            id="test_an_empty_file_before_the_edit_comes_back_empty",
        ),
    ],
)
def test_an_undone_hunk_restores_the_text_before_the_edit(text: str, lines: list[dict[str, object]], expected: str) -> None:
    assert unpatched(text, lines) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/helper.py", True),
        ("pkg/tests/helper.py", True),
        ("test/util.py", True),
        ("src/test_app.py", True),
        ("src/app_test.py", True),
        ("conftest.py", True),
        ("src/conftest.py", True),
        ("src/app.py", False),
    ],
)
def test_a_file_is_a_test_by_folder_or_by_module_name(*, path: str, expected: bool) -> None:
    assert is_test(PurePath(path)) is expected
