import ast
from pathlib import Path

import pytest

from quality_gates.passthrough import _find_class, _is_abstract, _is_decorator, _is_seam, _method, _stores

PATH = Path("m.py")
CONCRETE = "class Concrete(Level0):\n    def fetch(self, key):\n        return super().fetch(key)\n"


def hierarchy(hops: int) -> str:
    text = CONCRETE
    for index in range(hops):
        text += f"\n\nclass Level{index}(Level{index + 1}):\n    pass\n"
    return text + f"\n\nclass Level{hops}:\n    @abstractmethod\n    def fetch(self, key):\n        raise NotImplementedError\n"


def parse_class(text: str, name: str) -> tuple[ast.Module, ast.ClassDef]:
    tree = ast.parse(text)
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)
    return tree, owner


def fetch_of(owner: ast.ClassDef) -> ast.FunctionDef:
    return next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == "fetch")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("return 1", id="test_a_forward_that_returns_no_call_is_not_a_seam"),
        pytest.param("return helper(key)", id="test_a_plain_function_call_is_not_a_seam"),
        pytest.param("return cache.fetch(key)", id="test_a_call_on_a_bare_name_is_not_a_seam"),
    ],
)
def test_a_method_that_is_not_a_super_call_is_not_a_seam(body: str):
    tree, owner = parse_class(f"class Concrete:\n    def fetch(self, key):\n        {body}\n", "Concrete")
    assert _is_seam(PATH, tree, owner, fetch_of(owner)) is False


@pytest.mark.parametrize(
    ("tree_given", "owner_given"),
    [
        pytest.param(False, True, id="test_a_super_call_without_a_tree_is_not_a_seam"),
        pytest.param(True, False, id="test_a_super_call_without_an_owner_is_not_a_seam"),
    ],
)
def test_a_super_call_without_a_tree_or_an_owner_is_not_a_seam(*, tree_given: bool, owner_given: bool):
    tree, owner = parse_class(CONCRETE, "Concrete")
    assert _is_seam(PATH, tree if tree_given else None, owner if owner_given else None, fetch_of(owner)) is False


def test_a_super_call_reaches_an_abstract_method_three_bases_up():
    tree, owner = parse_class(hierarchy(3), "Concrete")
    assert _is_seam(PATH, tree, owner, fetch_of(owner)) is True


@pytest.mark.parametrize(
    ("hops", "depth", "expected"),
    [
        pytest.param(1, 0, True, id="test_an_abstract_method_is_found_within_four_base_classes-1"),
        pytest.param(3, 0, True, id="test_an_abstract_method_is_found_within_four_base_classes-3"),
        pytest.param(4, 0, False, id="test_an_abstract_method_is_found_within_four_base_classes-4"),
        pytest.param(1, 4, False, id="test_the_abstract_search_at_the_depth_limit_finds_nothing"),
    ],
)
def test_an_abstract_method_is_found_only_within_the_base_class_depth(hops: int, depth: int, *, expected: bool):
    tree, owner = parse_class(hierarchy(hops), "Concrete")
    assert _is_abstract((PATH, tree, owner), "fetch", depth) is expected


def test_a_class_without_an_initializer_is_not_a_decorator():
    text = "class Plain(Port):\n    def save(self, record):\n        return self._inner.save(record)\n"
    _, owner = parse_class(text, "Plain")
    assert _is_decorator(owner, "_inner") is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("self._inner: Port = inner", False, id="test_an_annotated_assignment_stores_nothing"),
        pytest.param("self._inner = build(inner)", False, id="test_an_assignment_of_a_call_stores_nothing"),
        pytest.param("self._inner = inner", True, id="test_an_assignment_of_a_wrapped_name_stores_it"),
    ],
)
def test_an_assignment_stores_the_wrapped_name_only(text: str, *, expected: bool):
    statement = ast.parse(text).body[0]
    assert _stores(statement, {"inner"}, "_inner") is expected


def test_a_missing_method_is_none():
    _, owner = parse_class(CONCRETE, "Concrete")
    assert _method(owner, "save") is None


def test_a_class_missing_from_the_imported_module_is_not_found(repository: Path):
    (repository / "src" / "ports.py").write_text("class Other:\n    pass\n")
    path = repository / "tests" / "test_port.py"
    path.parent.mkdir()
    tree = ast.parse("from ports import Port\n")
    assert _find_class(path, tree, "Port") is None
