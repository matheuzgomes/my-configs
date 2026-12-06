import ast
import io
import tokenize
from pathlib import Path

import pytest

from quality_gates.comments import (
    COMMENT_MESSAGE,
    COMMENT_RULE,
    PRAGMA_MESSAGE,
    PRAGMA_RULE,
    _comment_violation,
    _is_bare_string,
    _is_interpreter_directive,
    _scopes,
)
from quality_gates.violation import Violation


def _first_comment(source: str) -> tokenize.TokenInfo:
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return next(token for token in tokens if token.type == tokenize.COMMENT)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("#!/usr/bin/env python3\nx = 1\n", True),
        ("#!/bin/sh\n", True),
        ("# -*- coding: utf-8 -*-\nx = 1\n", True),
        ("x = 1\n# coding: utf-8\n", True),
        ("x = 1\n#!/bin/sh\n", False),
        ("x = 1\n# plain\n", False),
        ("x = 1\ny = 2\n# coding: utf-8\n", False),
        ("# plain\nx = 1\n", False),
    ],
)
def test_only_a_shebang_or_coding_cookie_on_the_first_two_lines_is_a_directive(*, source: str, expected: bool):
    assert _is_interpreter_directive(_first_comment(source)) is expected


def test_scopes_name_nested_definitions_with_their_dotted_path():
    tree = ast.parse("class Outer:\n    def method(self):\n        def inner():\n            pass\n")

    assert list(_scopes(tree)) == [
        (1, 4, "Outer"),
        (2, 4, "Outer.method"),
        (3, 4, "Outer.method.inner"),
    ]


def test_scopes_keep_the_class_prefix_for_a_method_inside_a_plain_block():
    tree = ast.parse("class Outer:\n    if True:\n        def method():\n            pass\n")

    assert list(_scopes(tree)) == [
        (1, 4, "Outer"),
        (3, 4, "Outer.method"),
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "@wrap\n@other\ndef run():\n    pass\n",
            [(1, 4, "run")],
            id="test_scopes_start_a_decorated_definition_at_its_first_decorator",
        ),
        pytest.param(
            "if True:\n    async def fetch():\n        pass\n",
            [(2, 3, "fetch")],
            id="test_scopes_of_a_module_with_a_top_level_block_keep_plain_names",
        ),
    ],
)
def test_scopes_of_decorated_and_top_level_block_definitions(source: str, expected: list[tuple[int, int, str]]):
    assert list(_scopes(ast.parse(source))) == expected


def test_scopes_of_a_module_without_definitions_are_empty():
    assert list(_scopes(ast.parse("x = 1\n"))) == []


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (ast.parse("'text'").body[0], True),
        (ast.parse("b'bytes'").body[0], True),
        (ast.parse("f'{x}'").body[0], True),
        (ast.parse("1").body[0], False),
        (ast.parse("None").body[0], False),
        (ast.parse("x").body[0], False),
        (ast.parse("x = 'a'").body[0], False),
    ],
)
def test_only_an_expression_statement_holding_a_string_is_a_bare_string(*, node: ast.stmt, expected: bool):
    assert _is_bare_string(node) is expected


@pytest.mark.parametrize(
    ("line", "comment", "rule", "message"),
    [(3, "# noqa: E501", PRAGMA_RULE, PRAGMA_MESSAGE), (7, "# add them up", COMMENT_RULE, COMMENT_MESSAGE)],
    ids=["pragma", "plain-comment"],
)
def test_a_comment_is_reported_with_the_rule_of_its_kind(tmp_path: Path, line: int, comment: str, rule: str, message: str):
    violation = _comment_violation(tmp_path / "a.py", line, comment)

    assert violation == Violation(str(tmp_path / "a.py"), line, rule, message, comment)
