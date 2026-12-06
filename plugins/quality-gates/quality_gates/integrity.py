"""Tests that can pass without checking anything, judged on the lines a session changed.

Flags pytest and unittest skips and xfails (also through import aliases, bound names, getattr and skipTest), empty
parametrize lists, hypothesis settings that suppress a health check, change the phases, run fewer than 100 examples
or take unpacked options, an assert on a constant, and a test function with no assertion. A call counts as a check
when it is an assert method on any object, pytest.fail, a context manager such as pytest.raises that reads a value,
or an assert helper that really checks: one defined in the same module, or imported from a module under tests/.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final, NamedTuple

from quality_gates import repo, source
from quality_gates.violation import Violation

if TYPE_CHECKING:
    from typing import TypeIs

SKIP_NAMES: Final[frozenset[str]] = frozenset(
    {
        "pytest.mark.skip",
        "pytest.mark.skipif",
        "pytest.mark.xfail",
        "pytest.skip",
        "pytest.xfail",
        "pytest.importorskip",
        "unittest.skip",
        "unittest.skipIf",
        "unittest.skipUnless",
        "unittest.expectedFailure",
    }
)
SKIP_ATTRIBUTES: Final[frozenset[str]] = frozenset({"skipTest"})
SKIP_GETATTR_NAMES: Final[frozenset[str]] = frozenset(
    {"skip", "skipif", "xfail", "importorskip", "skipTest", "skipIf", "skipUnless", "expectedFailure"}
)
SETTINGS_NAMES: Final[frozenset[str]] = frozenset(
    {"settings", "hypothesis.settings", "settings.register_profile", "hypothesis.settings.register_profile"}
)
CONTEXT_NAMES: Final[frozenset[str]] = frozenset(
    {"pytest.raises", "pytest.warns", "pytest.RaisesGroup", "pytest.RaisesExc"}
)
PARAMETRIZE: Final[str] = "pytest.mark.parametrize"
FIXTURE: Final[str] = "pytest.fixture"
PYTEST_FAIL: Final[str] = "pytest.fail"
TEST_CLASS_PREFIX: Final[str] = "Test"
TEST_PREFIX: Final[str] = "test"
ASSERT_PREFIXES: Final[tuple[str, ...]] = ("assert", "_assert")
MIN_EXAMPLES: Final[int] = 100
GETATTR_NAME_INDEX: Final[int] = 1
ALIAS_PASSES: Final[int] = 2
ISINSTANCE_ARGS: Final[int] = 2
SKIP_RULE: Final[str] = "test-skip"
SETTINGS_RULE: Final[str] = "test-hypothesis-settings"
EMPTY_RULE: Final[str] = "test-empty-parametrize"
CONSTANT_RULE: Final[str] = "test-constant-assert"
NO_ASSERTION_RULE: Final[str] = "test-no-assertion"
SKIP: Final[str] = "pytest skip or xfail is not allowed: make the test pass, or delete it"
SUPPRESSION: Final[str] = "hypothesis health-check suppression is not allowed: fix what the check reports"
FEW_EXAMPLES: Final[str] = "hypothesis max_examples below 100 is not allowed: use an int literal of 100 or more"
UNPACKED: Final[str] = "hypothesis settings with unpacked options cannot be checked: pass each option by name"
PHASES: Final[str] = "hypothesis phases can skip the checks: keep the default phases"
EMPTY: Final[str] = "an empty parametrize list runs no case: give it cases, or delete the test"
CONSTANT: Final[str] = "assert on a constant checks nothing: assert on what the user sees"
NO_ASSERTION: Final[str] = "test has no assertion: assert on what the user sees, or delete the test"
CALL_READS: Final[tuple[type[ast.AST], ...]] = (ast.Attribute, ast.Call, ast.Subscript)
RUNTIME_READS: Final[tuple[type[ast.AST], ...]] = (
    *CALL_READS,
    ast.Await,
    ast.Starred,
    ast.comprehension,
    ast.Import,
    ast.ImportFrom,
)
EFFECTFUL: Final[tuple[type[ast.AST], ...]] = (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)
SAME_SIDE_OPERATORS: Final[tuple[type[ast.cmpop], ...]] = (ast.Eq, ast.Is, ast.LtE, ast.GtE)
DEBUG_NAME: Final[str] = "__debug__"
LEN: Final[str] = "len"
ISINSTANCE: Final[str] = "isinstance"
OBJECT: Final[str] = "object"


class Finding(NamedTuple):
    """One finding before it becomes a violation: its line, rule, message, and anchor when the line text is not one."""

    line: int
    rule: str
    message: str
    anchor: str = ""


@dataclass(slots=True)
class _Scan:
    """The repository root and the checkers already found in each helper module."""

    root: Path
    checkers: dict[Path, set[str]] = field(default_factory=dict)


def integrity(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Test-integrity findings the session introduced: on changed lines, and on the tests it touched."""
    if not source.is_test(path):
        return []
    tree = source.parse(after)
    if tree is None:
        return []
    found = [finding for finding in _line_findings(tree, aliases_of(tree)) if finding.line in changed]
    if source.is_test_module(path):
        found += _no_assertion(path, tree, source.parse(before), changed, _Scan(repo.root(path)))
    lines = after.splitlines()
    return [
        Violation(str(path), finding.line, finding.rule, finding.message, finding.anchor or _line_text(lines, finding.line))
        for finding in found
    ]


def _line_text(lines: list[str], line: int) -> str:
    return lines[line - 1].strip() if 0 < line <= len(lines) else str(line)


def _line_findings(tree: ast.Module, aliases: dict[str, str]) -> Iterator[Finding]:
    yield from _skips(tree, aliases)
    yield from _settings(tree, aliases)
    yield from _empty_parametrize(tree, aliases)
    yield from _constant_asserts(tree)


def _skips(tree: ast.Module, aliases: dict[str, str]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if _is_skip(node, aliases):
            yield Finding(node.lineno, SKIP_RULE, SKIP)


def _is_skip(node: ast.AST, aliases: dict[str, str]) -> bool:
    if isinstance(node, ast.Name | ast.Attribute) and dotted(node, aliases) in SKIP_NAMES:
        return True
    if isinstance(node, ast.Attribute) and node.attr in SKIP_ATTRIBUTES:
        return True
    return isinstance(node, ast.Call) and _is_skip_getattr(node)


def _is_skip_getattr(call: ast.Call) -> bool:
    if not (isinstance(call.func, ast.Name) and call.func.id == "getattr") or len(call.args) <= GETATTR_NAME_INDEX:
        return False
    attribute: ast.expr = call.args[GETATTR_NAME_INDEX]
    return isinstance(attribute, ast.Constant) and attribute.value in SKIP_GETATTR_NAMES


def _settings(tree: ast.Module, aliases: dict[str, str]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func, aliases) in SETTINGS_NAMES:
            yield from _keyword_findings(node)


def _keyword_findings(call: ast.Call) -> Iterator[Finding]:
    for keyword in call.keywords:
        if (message := _setting_message(keyword)) is not None:
            yield Finding(call.lineno, SETTINGS_RULE, message)


def _setting_message(keyword: ast.keyword) -> str | None:
    if keyword.arg is None:
        return UNPACKED
    if keyword.arg == "suppress_health_check":
        return SUPPRESSION
    if keyword.arg == "phases":
        return PHASES
    if keyword.arg == "max_examples" and not _is_enough_examples(keyword.value):
        return FEW_EXAMPLES
    return None


def _is_enough_examples(value: ast.expr) -> bool:
    return (
        isinstance(value, ast.Constant)
        and isinstance(value.value, int)
        and not isinstance(value.value, bool)
        and value.value >= MIN_EXAMPLES
    )


def _empty_parametrize(tree: ast.Module, aliases: dict[str, str]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func, aliases) == PARAMETRIZE and _is_empty_cases(node):
            yield Finding(node.lineno, EMPTY_RULE, EMPTY)


def _is_empty_cases(call: ast.Call) -> bool:
    cases: ast.expr | None = call.args[1] if len(call.args) > 1 else None
    for keyword in call.keywords:
        if keyword.arg == "argvalues":
            cases = keyword.value
    return isinstance(cases, ast.List | ast.Tuple) and not cases.elts


def _constant_asserts(tree: ast.Module) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and _is_constant(node.test):
            yield Finding(node.lineno, CONSTANT_RULE, CONSTANT)


def _is_constant(test: ast.expr) -> bool:
    return _is_truthy_literal(test) or _is_constant_value(test)


def _is_truthy_literal(test: ast.expr) -> bool:
    if isinstance(test, ast.Dict):
        return any(key is not None for key in test.keys)
    return isinstance(test, ast.List | ast.Tuple | ast.Set) and any(
        not isinstance(item, ast.Starred) for item in test.elts
    )


def _is_constant_value(test: ast.expr) -> bool:
    if isinstance(test, ast.NamedExpr):
        return _is_constant(test.value)
    if isinstance(test, ast.BoolOp):
        return _is_constant_bool(test)
    if isinstance(test, ast.UnaryOp | ast.IfExp | ast.Compare):
        return _is_constant_composite(test)
    return _is_constant_atom(test)


def _is_constant_composite(test: ast.UnaryOp | ast.IfExp | ast.Compare) -> bool:
    if isinstance(test, ast.UnaryOp):
        return _is_constant(test.operand)
    if isinstance(test, ast.IfExp):
        return _is_constant_if(test)
    return _is_tautology(test) or all(_is_constant_part(part) for part in (test.left, *test.comparators))


def _is_constant_part(part: ast.expr) -> bool:
    """A comparison needs the value of each part, so a BoolOp counts only when all its operands are constant."""
    if isinstance(part, ast.BoolOp):
        return all(_is_constant_part(value) for value in part.values)
    return _is_constant_value(part)


def _is_constant_atom(test: ast.expr) -> bool:
    return (
        isinstance(test, ast.Lambda)
        or (isinstance(test, ast.Name) and test.id == DEBUG_NAME)
        or _is_isinstance_of_object(test)
        or not _reads_value((test,))
    )


def _is_constant_bool(test: ast.BoolOp) -> bool:
    if isinstance(test.op, ast.Or):
        return any(_is_truthy_constant(value) for value in test.values) or all(
            _is_constant(value) for value in test.values
        )
    return any(_is_falsy_literal(value) for value in test.values) or all(_is_constant(value) for value in test.values)


def _is_truthy_constant(value: ast.expr) -> bool:
    """A constant that is not a falsy literal, so it decides an Or. Not evaluated: `1 == 1` counts as truthy."""
    return _is_constant(value) and not _is_falsy_literal(value)


def _is_falsy_literal(value: ast.expr) -> bool:
    if isinstance(value, ast.BoolOp):
        falsy: list[bool] = [_is_falsy_literal(item) for item in value.values]
        return any(falsy) if isinstance(value.op, ast.And) else all(falsy)
    if isinstance(value, ast.List | ast.Tuple | ast.Set):
        return not value.elts
    if isinstance(value, ast.Dict):
        return not value.keys
    return isinstance(value, ast.Constant) and not value.value


def _is_constant_if(test: ast.IfExp) -> bool:
    return isinstance(test.test, ast.Constant) and _is_constant(test.body if test.test.value else test.orelse)


def _is_isinstance_of_object(test: ast.expr) -> bool:
    return (
        isinstance(test, ast.Call)
        and _is_builtin(test.func, ISINSTANCE)
        and len(test.args) == ISINSTANCE_ARGS
        and _is_builtin(test.args[1], OBJECT)
    )


def _is_tautology(test: ast.Compare) -> bool:
    sides: list[ast.expr] = [test.left, *test.comparators]
    return _is_nonnegative_len(test) or any(
        isinstance(operator, SAME_SIDE_OPERATORS)
        and ast.dump(sides[index]) == ast.dump(sides[index + 1])
        and not _has_effect(sides[index])
        for index, operator in enumerate(test.ops)
    )


def _is_nonnegative_len(test: ast.Compare) -> bool:
    if len(test.ops) != 1:
        return False
    operator: ast.cmpop = test.ops[0]
    left: ast.expr = test.left
    right: ast.expr = test.comparators[0]
    if isinstance(operator, ast.GtE):
        return _is_len(left) and _is_zero(right)
    return isinstance(operator, ast.LtE) and _is_zero(left) and _is_len(right)


def _is_len(expr: ast.expr) -> bool:
    return isinstance(expr, ast.Call) and _is_builtin(expr.func, LEN) and len(expr.args) == 1


def _is_zero(expr: ast.expr) -> bool:
    return isinstance(expr, ast.Constant) and expr.value == 0


def _is_builtin(expr: ast.expr, name: str) -> bool:
    return isinstance(expr, ast.Name) and expr.id == name


def _has_effect(expr: ast.expr) -> bool:
    return any(isinstance(node, EFFECTFUL) for node in ast.walk(expr))


def _no_assertion(
    path: Path, tree: ast.Module, before: ast.Module | None, changed: frozenset[int], scan: _Scan
) -> list[Finding]:
    legacy: set[str] = {function.qualname for function in _unchecked(path, before, scan)}
    return [
        Finding(function.head, NO_ASSERTION_RULE, NO_ASSERTION, function.qualname)
        for function in _unchecked(path, tree, scan)
        if function.touches(changed) and function.qualname not in legacy
    ]


def _unchecked(path: Path, tree: ast.Module | None, scan: _Scan) -> list[source.Function]:
    if tree is None:
        return []
    aliases: dict[str, str] = aliases_of(tree)
    checkers: set[str] = _checkers(tree, aliases, path, scan, set())
    return [
        function
        for function in _collected(tree, aliases)
        if not _checks_something(function.node, checkers, aliases)
    ]


def _checkers(tree: ast.Module, aliases: dict[str, str], path: Path, scan: _Scan, visited: set[Path]) -> set[str]:
    seed: set[str] = _imported_checkers(aliases, scan, visited | {path})
    return _checking_helpers(tree, aliases, seed)


def _imported_checkers(aliases: dict[str, str], scan: _Scan, visited: set[Path]) -> set[str]:
    found: set[str] = set()
    for local, origin in aliases.items():
        module, _, attribute = origin.rpartition(".")
        target: Path | None = _module_file(module, scan.root) if module and attribute.startswith(ASSERT_PREFIXES) else None
        if target is not None and target not in visited and attribute in _module_checkers(target, scan, visited):
            found.add(local)
    return found


def _module_checkers(path: Path, scan: _Scan, visited: set[Path]) -> set[str]:
    if path not in scan.checkers:
        text: str | None = repo.text(path)
        tree: ast.Module | None = source.parse(text) if text is not None else None
        scan.checkers[path] = set() if tree is None else _checkers(tree, aliases_of(tree), path, scan, visited)
    return scan.checkers[path]


def _module_file(module: str, root: Path) -> Path | None:
    parts: list[str] = module.split(".")
    for base in (root / "tests", root):
        candidate: Path = base.joinpath(*parts)
        for option in (candidate.with_suffix(".py"), candidate / "__init__.py"):
            if option.is_file():
                return option
    return None


def _checking_helpers(tree: ast.Module, aliases: dict[str, str], seed: set[str]) -> set[str]:
    helpers: dict[str, source.FunctionNode] = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(ASSERT_PREFIXES)
    }
    return _grow_checkers(helpers, aliases, set(seed))


def _grow_checkers(helpers: dict[str, source.FunctionNode], aliases: dict[str, str], checkers: set[str]) -> set[str]:
    for _ in helpers:
        pending = {name for name in helpers.keys() - checkers if _checks_something(helpers[name], checkers, aliases)}
        if not pending:
            return checkers
        checkers |= pending
    return checkers


def _checks_something(function: source.FunctionNode, checkers: set[str], aliases: dict[str, str]) -> bool:
    return any(_is_check(node, checkers, aliases) for statement in function.body for node in ast.walk(statement))


def _is_check(node: ast.AST, checkers: set[str], aliases: dict[str, str]) -> bool:
    if isinstance(node, ast.Assert):
        return not _is_constant(node.test)
    if isinstance(node, ast.With | ast.AsyncWith):
        return any(_is_context_check(item.context_expr, aliases) for item in node.items) and _reads_value(node.body)
    if isinstance(node, ast.Call):
        return _is_call_check(node, checkers, aliases)
    return False


def _is_call_check(call: ast.Call, checkers: set[str], aliases: dict[str, str]) -> bool:
    if isinstance(call.func, ast.Attribute) and call.func.attr.startswith(ASSERT_PREFIXES):
        return True
    return _callee(call.func) in checkers or dotted(call.func, aliases) == PYTEST_FAIL


def _is_context_check(expr: ast.expr, aliases: dict[str, str]) -> bool:
    return isinstance(expr, ast.Call) and dotted(expr.func, aliases) in CONTEXT_NAMES


def _reads_value(body: Iterable[ast.AST]) -> bool:
    return any(_is_runtime_read(node) for statement in body for node in _value_nodes(statement))


def _value_nodes(statement: ast.AST) -> Iterator[ast.AST]:
    annotations: set[int] = {
        id(part)
        for node in ast.walk(statement)
        if isinstance(node, ast.AnnAssign)
        for part in ast.walk(node.annotation)
    }
    return (node for node in ast.walk(statement) if id(node) not in annotations)


def _is_runtime_read(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return not isinstance(node.ctx, ast.Store)
    return isinstance(node, RUNTIME_READS)


def _callee(func: ast.expr) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _collected(tree: ast.Module, aliases: Mapping[str, str]) -> Iterator[source.Function]:
    functions: dict[ast.AST, source.Function] = {function.node: function for function in source.functions(tree)}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name.startswith(TEST_CLASS_PREFIX):
            yield from (functions[item] for item in node.body if _is_test(item, aliases))
        elif _is_test(node, aliases):
            yield functions[node]


def _is_test(node: ast.stmt, aliases: Mapping[str, str]) -> TypeIs[source.FunctionNode]:
    return (
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name.startswith(TEST_PREFIX)
        and not _is_fixture(node, aliases)
    )


def _is_fixture(function: source.FunctionNode, aliases: Mapping[str, str]) -> bool:
    return any(dotted(_decorator_target(decorator), aliases) == FIXTURE for decorator in function.decorator_list)


def _decorator_target(decorator: ast.expr) -> ast.expr:
    return decorator.func if isinstance(decorator, ast.Call) else decorator


def aliases_of(tree: ast.Module) -> dict[str, str]:
    """Local names bound to imports or to other dotted names, resolved to the dotted name they stand for."""
    nodes: list[ast.AST] = list(ast.walk(tree))
    aliases: dict[str, str] = _import_aliases(nodes)
    bindings: list[tuple[str, ast.expr]] = [pair for node in nodes for pair in _alias_bindings(node)]
    for _ in range(ALIAS_PASSES):
        for name, value in bindings:
            resolved: str | None = dotted(value, aliases)
            if resolved is not None:
                aliases[name] = resolved
    return aliases


def _alias_bindings(node: ast.AST) -> Iterator[tuple[str, ast.expr]]:
    if isinstance(node, ast.Assign):
        for target in node.targets:
            yield from _target_bindings(target, node.value)
    elif isinstance(node, ast.AnnAssign | ast.NamedExpr) and node.value is not None:
        yield from _target_bindings(node.target, node.value)


def _target_bindings(target: ast.expr, value: ast.expr) -> Iterator[tuple[str, ast.expr]]:
    if isinstance(target, ast.Name):
        yield target.id, value
    elif isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple) and len(target.elts) == len(value.elts):
        for index, name in enumerate(target.elts):
            if isinstance(name, ast.Name):
                yield name.id, value.elts[index]


def _import_aliases(nodes: Iterable[ast.AST]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in nodes:
        aliases.update(_imported_names(node))
    return aliases


def _imported_names(node: ast.AST) -> dict[str, str]:
    if isinstance(node, ast.Import):
        return {item.asname or item.name: item.name for item in node.names}
    if isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
        return {item.asname or item.name: f"{node.module}.{item.name}" for item in node.names}
    return {}


def dotted(node: ast.expr, aliases: Mapping[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base: str | None = dotted(node.value, aliases)
        return None if base is None else f"{base}.{node.attr}"
    return None
