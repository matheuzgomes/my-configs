"""No new comments, suppression pragmas or bare strings: information lives in the code."""

import ast
import io
import re
import tokenize
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from quality_gates import source
from quality_gates.violation import Violation

COMMENT_RULE = "no-comments"
PRAGMA_RULE = "no-pragmas"
COMMENT_MESSAGE = "comment is not allowed: move its information into the code, or delete it"
STRING_MESSAGE = "bare string is not allowed: delete it, or make it the docstring"
PRAGMA_MESSAGE = "suppression pragma is not allowed: fix what it silences instead"
DIRECTIVE_LINES = 2
ENCODING_COOKIE = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")
PRAGMA = re.compile(
    r"#\s*(noqa|type:\s*ignore|pragma\s*:|pylint\s*:|nosec|fmt\s*:|isort\s*:|pyright\s*:|mypy\s*:|pyrefly\s*:|ruff\s*:|complexipy|nolint)",
    re.IGNORECASE,
)
DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE_NODES = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
STRING_NODES = tuple(node for node in (ast.JoinedStr, getattr(ast, "TemplateStr", None)) if node)

type Item = tuple[int, str]


def comments(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Comments and bare strings the session wrote on its changed lines."""
    new_scope = _lines_in_new_scope(source.parse(before), source.parse(after))
    written = _fresh(_comment_items(after), _comment_items(before), changed, new_scope)
    found = [_comment_violation(path, line, text) for line, text in written]
    strings = _fresh(_bare_strings(source.parse(after)), _bare_strings(source.parse(before)), changed)
    found += [Violation(str(path), line, COMMENT_RULE, STRING_MESSAGE, text) for line, text in strings]
    return found


def _fresh(
    current: list[Item], previous: list[Item], changed: frozenset[int], new_scope: frozenset[int] = frozenset()
) -> list[Item]:
    pool = Counter(text for _, text in previous)
    pool.subtract(text for line, text in current if line not in changed)
    written = []
    for line, text in current:
        if line not in changed:
            continue
        if pool[text] > 0 and line not in new_scope:
            pool[text] -= 1
            continue
        written.append((line, text))
    return written


def _lines_in_new_scope(before: ast.Module | None, after: ast.Module | None) -> frozenset[int]:
    if before is None or after is None:
        return frozenset()
    known = {name for *_, name in _scopes(before)}
    owner: dict[int, str] = {}
    for start, end, name in _scopes(after):
        owner.update(dict.fromkeys(range(start, end + 1), name))
    return frozenset(line for line, name in owner.items() if name not in known)


def _scopes(tree: ast.AST, prefix: str = "") -> Iterator[tuple[int, int, str]]:
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, SCOPE_NODES):
            name = f"{prefix}{node.name}"
            first = min((decorator.lineno for decorator in node.decorator_list), default=node.lineno)
            yield first, node.end_lineno or node.lineno, name
            yield from _scopes(node, f"{name}.")
        else:
            yield from _scopes(node, prefix)


def _comment_items(text: str) -> list[Item]:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    return [
        (token.start[0], token.string.strip())
        for token in tokens
        if token.type == tokenize.COMMENT and not _is_interpreter_directive(token)
    ]


def _is_interpreter_directive(token: tokenize.TokenInfo) -> bool:
    line = token.start[0]
    if line > DIRECTIVE_LINES:
        return False
    if line == 1 and token.line.startswith("#!"):
        return True
    return ENCODING_COOKIE.match(token.line) is not None


def _comment_violation(path: Path, line: int, text: str) -> Violation:
    if PRAGMA.search(text):
        return Violation(str(path), line, PRAGMA_RULE, PRAGMA_MESSAGE, text)
    return Violation(str(path), line, COMMENT_RULE, COMMENT_MESSAGE, text)


def _bare_strings(tree: ast.Module | None) -> list[Item]:
    if tree is None:
        return []
    docstrings = {id(node.body[0]) for node in ast.walk(tree) if isinstance(node, DOCSTRING_OWNERS) and node.body}
    return [
        (node.lineno, ast.unparse(node.value))
        for node in ast.walk(tree)
        if _is_bare_string(node) and id(node) not in docstrings
    ]


def _is_bare_string(node: ast.AST) -> bool:
    if not isinstance(node, ast.Expr):
        return False
    value = node.value
    return isinstance(value, STRING_NODES) or (isinstance(value, ast.Constant) and isinstance(value.value, str | bytes))
