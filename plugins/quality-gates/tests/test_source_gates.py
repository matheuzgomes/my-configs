from pathlib import Path, PurePath

import pytest

from quality_gates import source
from quality_gates.comments import comments
from quality_gates.passthrough import passthrough

LEGACY = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Module docstring."""


def keep(value):
    # existing comment
    return value
'''


def changed(before: str, after: str) -> frozenset[int]:
    return source.changed_lines(before, after)


def rules(found) -> list[tuple[int, str]]:
    return sorted((violation.line, violation.rule) for violation in found)


def test_changed_lines_are_the_added_and_rewritten_lines_of_the_new_text():
    assert changed("a\nb\nc\n", "a\nB\nc\nd\n") == {2, 4}


def test_the_text_before_an_edit_is_rebuilt_from_its_hunks():
    hunks = [{"oldStart": 2, "oldLines": 2, "newStart": 2, "newLines": 3, "lines": [" b", "-c", "+C", "+d"]}]
    assert source.unpatched("a\nb\nC\nd\n", hunks) == "a\nb\nc\n"
    assert source.unpatched("a\nb\nX\nd\n", hunks) is None


def test_a_test_module_follows_pytest_file_naming():
    assert source.is_test_module(PurePath("test_a.py"))
    assert source.is_test_module(PurePath("a_test.py"))
    assert not source.is_test_module(PurePath("conftest.py"))
    assert not source.is_test_module(PurePath("a.py"))
    assert not source.is_test_module(PurePath("test_data.json"))


def test_functions_carry_qualified_names_and_decorator_start():
    tree = source.parse("class A:\n    @staticmethod\n    def run():\n        def inner():\n            pass\n")
    found = {function.qualname: (function.start, function.head) for function in source.functions(tree)}
    assert found == {"A.run": (2, 3), "A.run.<locals>.inner": (4, 4)}


def test_a_new_comment_is_blocked_and_the_directives_and_old_comments_are_not():
    after = LEGACY.replace("    return value\n", "    # why we return\n    return value\n")
    found = comments(Path("m.py"), LEGACY, after, changed(LEGACY, after))
    assert rules(found) == [(8, "no-comments")]


def test_a_comment_moved_to_another_line_is_not_new():
    after = LEGACY.replace("    # existing comment\n    return value\n", "    return value\n    # existing comment\n")
    assert comments(Path("m.py"), LEGACY, after, changed(LEGACY, after)) == []


@pytest.mark.parametrize(
    ("before", "after", "changed_lines", "expected"),
    [
        pytest.param(
            "x = = 1\n# keep this\n",
            "def g():\n    # keep this\n    return 2\n",
            frozenset({1, 2, 3}),
            [],
            id="test_a_comment_after_an_unparsable_before_falls_back_to_the_text_pool",
        ),
        pytest.param(
            "x = 1\n# keep this\ny = 2\n",
            "# keep this\nx = 1\ny = 2\n",
            frozenset({1}),
            [],
            id="test_an_old_comment_moved_between_module_lines_is_not_new",
        ),
    ],
)
def test_an_old_comment_that_only_moved_is_not_reported(
    before: str, after: str, changed_lines: frozenset[int], expected: list[tuple[int, str]]
):
    assert comments(Path("m.py"), before, after, changed_lines) == expected


@pytest.mark.parametrize(
    ("before", "after", "changed_lines", "line"),
    [
        pytest.param(
            "def f():\n    # keep this\n    return 1\n",
            "def f():\n    return 1\n\n\ndef g():\n    # keep this\n    return 2\n",
            frozenset({5, 6, 7}),
            6,
            id="test_an_old_comment_moved_into_a_new_function_is_new",
        ),
        pytest.param(
            "class C:\n    def a(self):\n        # keep this\n        return 1\n",
            "class C:\n    def a(self):\n        return 1\n\n    def m(self):\n        # keep this\n        return 2\n",
            frozenset({4, 5, 6, 7}),
            6,
            id="test_an_old_comment_moved_into_a_new_method_of_an_existing_class_is_new",
        ),
        pytest.param(
            "def f():\n    # keep this\n    return 1\n",
            "def f():\n    return 1\n\n\n@cache  # keep this\ndef g():\n    return 2\n",
            frozenset({5, 6, 7}),
            5,
            id="test_an_old_comment_moved_onto_the_decorator_of_a_new_function_is_new",
        ),
    ],
)
def test_an_old_comment_moved_into_new_code_is_reported(
    before: str, after: str, changed_lines: frozenset[int], line: int
):
    assert rules(comments(Path("m.py"), before, after, changed_lines)) == [(line, "no-comments")]


def test_a_suppression_pragma_is_its_own_rule():
    after = LEGACY.replace("    return value\n", "    return value  # type: ignore[return-value]\n")
    assert rules(comments(Path("m.py"), LEGACY, after, changed(LEGACY, after))) == [(8, "no-pragmas")]


def test_a_bare_string_is_blocked_and_a_docstring_is_not():
    after = LEGACY.replace("def keep(value):\n", 'def keep(value):\n    """Docstring."""\n    "stray note"\n')
    found = comments(Path("m.py"), LEGACY, after, changed(LEGACY, after))
    assert [(violation.rule, violation.anchor) for violation in found] == [("no-comments", "'stray note'")]


def test_forwarding_to_a_constructor_or_a_different_name_is_allowed():
    after = (
        "def build(name):\n    return Build(name)\n\n\n"
        "def load(path):\n    return reader.parse(path)\n\n\n"
        "async def close(handle):\n    await handle.close_now(handle)\n"
    )
    assert passthrough(Path("m.py"), "", after, changed("", after)) == []


def test_a_legacy_pass_through_that_the_session_touches_is_not_new():
    before = "def fetch(user):\n    return client.fetch(user)\n"
    after = 'def fetch(user):\n    """Fetch the user."""\n    return client.fetch(user)\n'
    assert passthrough(Path("m.py"), before, after, changed(before, after)) == []


ABSTRACT_BASE = (
    "from abc import ABC, abstractmethod\n\n\n"
    "class Port(ABC):\n"
    "    @abstractmethod\n"
    "    def fetch(self, key):\n"
    "        return key\n\n"
    "    def keep(self, key):\n"
    "        return key\n"
)


def test_an_override_that_calls_super_for_an_abstract_method_is_allowed():
    after = ABSTRACT_BASE + "\n\nclass Concrete(Port):\n    def fetch(self, key):\n        return super().fetch(key)\n"
    assert passthrough(Path("m.py"), ABSTRACT_BASE, after, changed(ABSTRACT_BASE, after)) == []


def test_an_override_that_calls_super_for_a_concrete_method_is_a_pass_through():
    after = ABSTRACT_BASE + "\n\nclass Concrete(Port):\n    def keep(self, key):\n        return super().keep(key)\n"
    found = passthrough(Path("m.py"), ABSTRACT_BASE, after, changed(ABSTRACT_BASE, after))
    assert [violation.anchor for violation in found] == ["Concrete.keep"]


def test_an_abstract_method_is_found_in_the_module_the_base_is_imported_from(repository: Path):
    (repository / "src" / "ports.py").write_text(ABSTRACT_BASE)
    path = repository / "tests" / "test_port.py"
    path.parent.mkdir()
    after = "from ports import Port\n\n\nclass Concrete(Port):\n    def fetch(self, key):\n        return super().fetch(key)\n"
    assert passthrough(path, "", after, changed("", after)) == []


DECORATOR = (
    "class Audited(Port):\n"
    "    def __init__(self, inner: Port, audit: Audit) -> None:\n"
    "        self._inner = inner\n"
    "        self._audit = audit\n\n"
    "    def save(self, record):\n"
    "        saved = self._inner.save(record)\n"
    "        self._audit.write(saved)\n"
    "        return saved\n\n"
    "    def fetch(self, key):\n"
    "        return self._inner.fetch(key)\n"
)


def test_a_decorator_forwarding_the_methods_it_does_not_change_is_allowed():
    assert passthrough(Path("m.py"), "", DECORATOR, changed("", DECORATOR)) == []


@pytest.mark.parametrize(
    ("after", "anchor"),
    [
        pytest.param(
            "def fetch(user, *, cache):\n    return client.fetch(user, cache=cache)\n",
            "fetch",
            id="test_a_new_same_name_forward_is_a_pass_through",
        ),
        pytest.param(
            DECORATOR.replace("inner: Port", "inner: Service"),
            "Audited.fetch",
            id="test_an_adapter_forwarding_to_an_object_of_another_type_is_a_pass_through",
        ),
        pytest.param(
            "class Audited(Port):\n"
            "    def __init__(self, inner: Port) -> None:\n"
            "        self._inner = inner\n\n"
            "    def fetch(self, key):\n"
            "        return self._inner.fetch(key)\n",
            "Audited.fetch",
            id="test_a_wrapper_that_only_forwards_is_a_pass_through",
        ),
    ],
)
def test_a_new_forward_is_reported_as_a_pass_through(after: str, anchor: str):
    found = passthrough(Path("m.py"), "", after, changed("", after))
    assert [(violation.rule, violation.anchor) for violation in found] == [("pass-through", anchor)]
