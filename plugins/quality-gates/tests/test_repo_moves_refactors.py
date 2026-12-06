from pathlib import Path

from quality_gates import moves


def test_deleted_texts_outside_a_repository_is_empty(tmp_path: Path) -> None:
    assert moves._deleted_texts(tmp_path) == {}
