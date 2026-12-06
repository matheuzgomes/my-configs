import os
import time
from pathlib import Path

import pytest

from quality_gates.state import SECONDS_PER_DAY, SESSION_SUFFIXES, Session, _prune_folder, _subfolders, prune


def _aged(folder: Path, name: str, days: float) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("{}", encoding="utf-8")
    when = time.time() - days * SECONDS_PER_DAY
    os.utime(path, (when, when))
    return path


def test_files_of_subagent_skips_file_it_never_edited() -> None:
    record = Session(originals={"a.py": "x"})
    assert record.files_of("sub-1") == {}


def test_files_of_main_thread_sees_every_file() -> None:
    record = Session(originals={"a.py": "x", "b.py": "y"})
    assert record.files_of("main") == {"a.py": "x", "b.py": "y"}


@pytest.mark.parametrize(
    ("options", "stale_days", "fresh_days"),
    [
        pytest.param({}, 14.5, 13.5, id="test_prune_defaults_to_fourteen_days"),
        pytest.param({"days": 14}, 15, 1, id="test_prune_removes_only_files_older_than_the_window"),
    ],
)
def test_prune_removes_only_files_older_than_the_window(
    plugin_data: Path, options: dict[str, int], stale_days: float, fresh_days: float
) -> None:
    stale = _aged(plugin_data / "sessions", "stale.json", stale_days)
    fresh = _aged(plugin_data / "sessions", "fresh.json", fresh_days)
    prune(**options)
    assert fresh.exists()
    assert not stale.exists()


@pytest.mark.parametrize(
    ("folder", "kept", "removed"),
    [("traces", "note.txt", "run.json"), ("reports", "notes.txt", "run.xml")],
)
def test_prune_removes_only_files_with_known_suffixes(plugin_data: Path, folder: str, kept: str, removed: str) -> None:
    kept_path = _aged(plugin_data / folder, kept, 30)
    removed_path = _aged(plugin_data / folder, removed, 30)
    prune(days=14)
    assert kept_path.exists()
    assert not removed_path.exists()


def test_subfolders_skips_symlinked_directories(tmp_path: Path) -> None:
    dryer = tmp_path / "dryer"
    (dryer / "real").mkdir(parents=True)
    os.symlink(dryer / "real", dryer / "link")
    assert _subfolders(dryer) == [dryer / "real"]


def test_prune_folder_removes_old_matching_regular_file(tmp_path: Path) -> None:
    old = _aged(tmp_path, "old.json", 30)
    _prune_folder(tmp_path, SESSION_SUFFIXES, time.time())
    assert not old.exists()


def test_prune_folder_keeps_symlink_even_when_its_target_is_old(tmp_path: Path) -> None:
    target = _aged(tmp_path / "elsewhere", "target.json", 30)
    link = tmp_path / "folder" / "link.json"
    link.parent.mkdir()
    os.symlink(target, link)
    when = time.time() - 30 * SECONDS_PER_DAY
    os.utime(link, (when, when), follow_symlinks=False)
    _prune_folder(link.parent, SESSION_SUFFIXES, time.time())
    assert link.is_symlink()


def test_prune_folder_keeps_file_modified_exactly_at_cutoff(tmp_path: Path) -> None:
    path = tmp_path / "edge.json"
    path.write_text("{}", encoding="utf-8")
    os.utime(path, (1_700_000_000, 1_700_000_000))
    _prune_folder(tmp_path, SESSION_SUFFIXES, 1_700_000_000.0)
    assert path.exists()


def test_prune_folder_ignores_file_that_cannot_be_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _aged(tmp_path, "locked.json", 30)

    def refuse(target: str) -> None:
        raise PermissionError(target)

    monkeypatch.setattr(os, "remove", refuse)
    _prune_folder(tmp_path, SESSION_SUFFIXES, time.time())
    assert path.exists()
