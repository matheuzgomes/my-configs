import re
from pathlib import Path

from quality_gates import runtime

HEX_NAME = re.compile(r"[0-9a-f]{16}")


def test_two_roots_get_different_folders_under_the_runtime_folder(tmp_path: Path) -> None:
    data = tmp_path / "data"
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    first_folder = runtime.folder(data, first)
    second_folder = runtime.folder(data, second)
    assert first_folder != second_folder
    assert first_folder.parent == data / "runtime"
    assert second_folder.parent == data / "runtime"
    assert HEX_NAME.fullmatch(first_folder.name)
    assert HEX_NAME.fullmatch(second_folder.name)


def test_a_symlink_to_a_root_keys_the_same_folder_as_the_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    link = tmp_path / "link"
    link.symlink_to(root)
    assert runtime.folder(tmp_path, link) == runtime.folder(tmp_path, root)
