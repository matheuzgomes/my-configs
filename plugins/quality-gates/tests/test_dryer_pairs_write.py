import os
import tempfile
import time
from pathlib import Path

import pytest
from dryer.model import Entry

from quality_gates import dryer_pairs, tools
from test_dryer_pairs import POOL_FILES, TOTAL, TOTAL_COPY, build


def test_write_stages_the_entry_beside_its_target(tmp_path: Path) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    dryer_pairs.Store(folder).write("abc", b"payload")
    assert [path.name for path in folder.iterdir()] == ["abc"]
    assert (folder / "abc").read_bytes() == b"payload"


def test_written_entry_is_read_back_from_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    dryer_pairs.Store(folder).write("abc", b"payload")
    assert dryer_pairs.Store(folder).read("abc") == b"payload"


def test_key_is_sixteen_hex_digits() -> None:
    digest = dryer_pairs.key("pin-a", 6)
    assert len(digest) == 16
    assert set(digest) <= set("0123456789abcdef")


def test_key_changes_when_the_module_source_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = tmp_path / "first.py"
    first.write_text("A = 1\n", encoding="utf-8")
    second = tmp_path / "second.py"
    second.write_text("A = 2\n", encoding="utf-8")
    monkeypatch.setattr(dryer_pairs, "__file__", str(first))
    before = dryer_pairs.key("pin-a", 6)
    monkeypatch.setattr(dryer_pairs, "__file__", str(second))
    after = dryer_pairs.key("pin-a", 6)
    assert before != after


def test_each_pin_uses_its_own_cache_folder(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    build(tree, {"src/a.py": TOTAL, "src/b.py": TOTAL_COPY})
    cache = tmp_path / "cache"
    for pin in ("pin-a", "pin-b"):
        request = {**tools.dryer_request(tree, [["src/a.py", 1, 6]], 0.8, 6, cache), "pin": pin}
        dryer_pairs.report(request)
    assert len(list(cache.iterdir())) == 2


def test_report_sizes_the_pool_from_the_machine_cpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree = tmp_path / "tree"
    build(tree, POOL_FILES)
    cache = tmp_path / "cache"
    monkeypatch.setattr(os, "process_cpu_count", lambda: 3)
    monkeypatch.setattr(dryer_pairs, "_store_batch", record_pid_once_two_are_running)
    dryer_pairs.report(tools.dryer_request(tree, [["src/m000.py", 1, 6]], 0.8, 6, cache))
    assert len([path for path in cache.rglob("*") if path.name.startswith("pid-")]) == 2


def test_write_stages_in_the_store_folder_not_the_default_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing"))
    store = dryer_pairs.Store(folder)
    store.write("abc", b"payload")
    assert store.unsaved == {}
    assert (folder / "abc").read_bytes() == b"payload"


def test_python_files_are_listed_in_path_order(tmp_path: Path) -> None:
    build(tmp_path, {"a/b.py": "", "a-c/x.py": ""})
    names = [path.relative_to(tmp_path.resolve()).as_posix() for path in dryer_pairs._python_files(tmp_path)]
    assert names == ["a-c/x.py", "a/b.py"]


def test_hash_is_the_little_endian_signed_blake2b_prefix() -> None:
    assert dryer_pairs._hash("x") == 5717441744405258058


def test_encode_of_no_entries_is_the_magic_and_an_empty_language() -> None:
    assert dryer_pairs._encode([]) == b"QGD1\x00"


def test_encode_stores_the_language_of_the_first_entry() -> None:
    entry = Entry(language="python", file="a.py", start_line=1, end_line=6, nodes=10, fingerprints=frozenset())
    assert dryer_pairs._encode([entry]).startswith(b"QGD1\x06python")


def record_pid_once_two_are_running(batch: list[tuple[Path, str]], root: Path, min_lines: int, folder: Path) -> dict[str, bytes]:
    """Hold each batch until two workers have recorded their pid, so no worker can take a second batch."""
    (folder / f"pid-{os.getpid()}").touch()
    deadline = time.monotonic() + 2
    while sum(path.name.startswith("pid-") for path in folder.iterdir()) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    return {}
