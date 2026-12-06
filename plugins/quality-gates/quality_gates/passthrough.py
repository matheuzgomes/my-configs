"""No new function that only hands its parameters to a callee of the same name.

Two forwards are seams the design needs, so they pass: an override that calls `super()` for a method
the base class declares abstract, which a concrete subclass must define, and a method of a decorator,
a class that wraps an object of its own base type, adds work in other methods, and forwards the rest.
"""

import ast
from pathlib import Path

from quality_gates import repo, source
from quality_gates.violation import Violation

RULE = "pass-through"
MESSAGE = "pass-through function is not allowed: call {callee} directly, or give this function work of its own"
RECEIVERS = frozenset({"self", "cls"})
ABSTRACT = "abstractmethod"
MAX_DEPTH = 4

type Located = tuple[Path, ast.Module, ast.ClassDef]


def passthrough(path: Path, before: str, after: str, changed: frozenset[int]) -> list[Violation]:
    """Functions the session changed that only forward their parameters, unless they did so before."""
    legacy = {function.qualname for function in source.functions(source.parse(before)) if _callee(function.node)}
    tree = source.parse(after)
    owners = _owners(tree)
    return [
        Violation(str(path), function.head, RULE, MESSAGE.format(callee=_callee(function.node)), function.qualname)
        for function in source.functions(tree)
        if function.touches(changed)
        and function.qualname not in legacy
        and _callee(function.node)
        and not _is_seam(path, tree, owners.get(function.node), function.node)
    ]


def _callee(node: source.FunctionNode) -> str | None:
    if node.decorator_list or node.name.startswith("__"):
        return None
    body = source.body_without_docstring(node)
    call = _forwarded_call(body[0]) if len(body) == 1 else None
    if call is None or not _forwards_every_parameter(node, call):
        return None
    name = _called_name(call)
    same = name.lstrip("_") == node.name.lstrip("_")
    return ast.unparse(call.func) if same and not name[:1].isupper() else None


def _forwarded_call(statement: ast.stmt) -> ast.Call | None:
    value = statement.value if isinstance(statement, ast.Return | ast.Expr) else None
    if isinstance(value, ast.Await):
        value = value.value
    return value if isinstance(value, ast.Call) else None


def _forwards_every_parameter(node: source.FunctionNode, call: ast.Call) -> bool:
    arguments = node.args
    declared = [argument.arg for argument in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]]
    declared += [argument.arg for argument in (arguments.vararg, arguments.kwarg) if argument]
    parameters = sorted(name for name in declared if name not in RECEIVERS)
    values = [*call.args, *(keyword.value for keyword in call.keywords)]
    unwrapped = [value.value if isinstance(value, ast.Starred) else value for value in values]
    if not all(isinstance(value, ast.Name) for value in unwrapped):
        return False
    return bool(parameters) and sorted(value.id for value in unwrapped) == parameters


def _called_name(call: ast.Call) -> str:
    target = call.func
    if isinstance(target, ast.Attribute):
        return target.attr
    return target.id if isinstance(target, ast.Name) else ""


def _owners(tree: ast.Module | None) -> dict[ast.AST, ast.ClassDef]:
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)] if tree else []
    return {member: owner for owner in classes for member in _methods(owner)}


def _is_seam(path: Path, tree: ast.Module | None, owner: ast.ClassDef | None, node: source.FunctionNode) -> bool:
    call = _forwarded_call(source.body_without_docstring(node)[0])
    receiver = call.func.value if call and isinstance(call.func, ast.Attribute) else None
    if tree is None or owner is None or receiver is None:
        return False
    if isinstance(receiver, ast.Call) and _last(receiver.func) == "super":
        return _is_abstract((path, tree, owner), node.name, 0)
    if isinstance(receiver, ast.Attribute) and isinstance(receiver.value, ast.Name) and receiver.value.id == "self":
        return _is_decorator(owner, receiver.attr)
    return False


def _is_abstract(located: Located, name: str, depth: int) -> bool:
    path, tree, owner = located
    bases = [_find_class(path, tree, _last(base)) for base in owner.bases] if depth < MAX_DEPTH else []
    return any(_declares_abstract(found, name, depth) for found in bases if found)


def _declares_abstract(located: Located, name: str, depth: int) -> bool:
    method = _method(located[2], name)
    if method is None:
        return _is_abstract(located, name, depth + 1)
    return any(_last(decorator) == ABSTRACT for decorator in method.decorator_list)


def _is_decorator(owner: ast.ClassDef, attribute: str) -> bool:
    initializer = _method(owner, "__init__")
    if initializer is None:
        return False
    bases = {_last(base) for base in owner.bases}
    arguments = initializer.args.args
    wrapped = {argument.arg for argument in arguments if argument.annotation and _last(argument.annotation) in bases}
    stored = any(_stores(statement, wrapped, attribute) for statement in initializer.body)
    return stored and any(_does_work(member) for member in _methods(owner))


def _stores(statement: ast.stmt, names: set[str], attribute: str) -> bool:
    if not isinstance(statement, ast.Assign) or not isinstance(statement.value, ast.Name):
        return False
    return statement.value.id in names and any(_last(target) == attribute for target in statement.targets)


def _does_work(member: source.FunctionNode) -> bool:
    return not member.name.startswith("__") and _callee(member) is None


def _methods(owner: ast.ClassDef) -> list[source.FunctionNode]:
    return [member for member in owner.body if isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef)]


def _method(owner: ast.ClassDef, name: str) -> source.FunctionNode | None:
    return next((member for member in _methods(owner) if member.name == name), None)


def _find_class(path: Path, tree: ast.Module, name: str) -> Located | None:
    local = next((node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == name), None)
    if local is not None:
        return path, tree, local
    for module in _imported_from(path, tree, name):
        text = repo.text(module)
        parsed = source.parse(text) if text is not None else None
        found = _top_class(parsed, name)
        if parsed and found:
            return module, parsed, found
    return None


def _top_class(tree: ast.Module | None, name: str) -> ast.ClassDef | None:
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)] if tree else []
    return next((node for node in classes if node.name == name), None)


def _imported_from(path: Path, tree: ast.Module, name: str) -> list[Path]:
    imports = [node for node in tree.body if isinstance(node, ast.ImportFrom)]
    statement = next((node for node in imports if any((alias.asname or alias.name) == name for alias in node.names)), None)
    if statement is None:
        return []
    parts = (statement.module or "").split(".")
    if statement.level:
        folders = [path.resolve().parents[statement.level - 1]]
    else:
        top = repo.root(path.resolve())
        folders = [top, top / "src"]
    return [file for folder in folders for file in (folder.joinpath(*parts).with_suffix(".py"), folder.joinpath(*parts, "__init__.py"))]


def _last(node: ast.expr) -> str:
    return ast.unparse(node).strip("'\"").rpartition(".")[2]
