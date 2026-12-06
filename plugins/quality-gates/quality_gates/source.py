"""Reading Python source: parse trees, functions with qualified names, and the lines an edit changed."""

import ast
import difflib
import functools
from dataclasses import dataclass
from operator import itemgetter
from pathlib import PurePath

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef

TEST_FOLDERS = frozenset({"tests", "test"})
_MATCHER = functools.partial(difflib.SequenceMatcher, autojunk=False)


@dataclass(frozen=True, slots=True)
class Function:
    """A function or method, with the lines it spans.

    start is the first decorator's line, head the line of `def`, end the last line of the body.
    """

    qualname: str
    start: int
    head: int
    end: int
    node: FunctionNode

    def touches(self, lines: frozenset[int]) -> bool:
        """Whether any of the lines falls inside the function."""
        return any(self.start <= line <= self.end for line in lines)


def parse(text: str) -> ast.Module | None:
    """The module's tree, or None when the text does not parse."""
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):
        return None


def syntax_error(text: str) -> SyntaxError | None:
    """The error that stops the text from parsing, if any."""
    try:
        ast.parse(text)
    except SyntaxError as error:
        return error
    return None


def functions(tree: ast.AST | None) -> list[Function]:
    """Every function in the tree, nested ones included, named `Class.method` or `outer.<locals>.inner`."""
    found: list[Function] = []
    if tree is not None:
        _collect(tree, "", found)
    return found


def _collect(node: ast.AST, prefix: str, found: list[Function]) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            _collect(child, f"{prefix}{child.name}.", found)
        elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            found.append(_function(child, f"{prefix}{child.name}"))
            _collect(child, f"{prefix}{child.name}.<locals>.", found)
        else:
            _collect(child, prefix, found)


def _function(node: FunctionNode, qualname: str) -> Function:
    start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
    return Function(qualname, start, node.lineno, node.end_lineno or node.lineno, node)


def by_head(found: list[Function]) -> dict[int, Function]:
    """Functions keyed by the line of their `def`, where linters anchor function-level findings."""
    return {function.head: function for function in found}


def body_without_docstring(node: FunctionNode) -> list[ast.stmt]:
    """The function's statements after its docstring."""
    first = node.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return node.body[1:]
    return node.body


def changed_lines(before: str, after: str) -> frozenset[int]:
    """Line numbers of `after` that an edit from `before` added or rewrote."""
    matcher = _MATCHER(a=before.splitlines(), b=after.splitlines())
    return frozenset(
        line + 1
        for tag, _, _, first, last in matcher.get_opcodes()
        if tag in {"replace", "insert"}
        for line in range(first, last)
    )


def unpatched(text: str, hunks: list[dict]) -> str | None:
    """The text before an edit, rebuilt from the text after it and the edit's unified-diff hunks.

    None when the text no longer matches the hunks, as when something rewrote the file after the edit.
    """
    lines = text.splitlines()
    for hunk in sorted(hunks, key=itemgetter("newStart"), reverse=True):
        start = hunk["newStart"] - 1 if hunk["newLines"] else hunk["newStart"]
        old = [line[1:] for line in hunk["lines"] if line[:1] in " -"]
        new = [line[1:] for line in hunk["lines"] if line[:1] in " +"]
        if lines[start : start + len(new)] != new:
            return None
        lines[start : start + len(new)] = old
    return "\n".join(lines) + ("\n" if lines else "")


def is_test(path: PurePath) -> bool:
    """Whether the file is a test module by the usual pytest layout."""
    name = path.name
    in_test_folder = not TEST_FOLDERS.isdisjoint(path.parts[:-1])
    return in_test_folder or is_test_module(path) or name == "conftest.py"


def is_test_module(path: PurePath) -> bool:
    """Whether the file holds collected tests by pytest's naming: `test_*.py` or `*_test.py`."""
    name = path.name
    return (name.startswith("test_") and name.endswith(".py")) or name.endswith("_test.py")
