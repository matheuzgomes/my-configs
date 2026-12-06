from pathlib import Path

from quality_gates import dryer_pairs
from test_dryer_pairs import TOTAL

NAME = "src/a.py"
DIGEST = "digest-a"
EMPTY_ENTRY = b"QGD1\x00"


def _forms_of(tmp_path: Path, text: str) -> tuple[list[dryer_pairs.Form], Path]:
    tree = tmp_path / "tree"
    (tree / "src").mkdir(parents=True)
    (tree / NAME).write_text(text, encoding="utf-8")
    folder = tmp_path / "cache"
    folder.mkdir()
    run = dryer_pairs.Run(
        root=tree,
        spans=[],
        threshold=0.8,
        min_lines=6,
        store=dryer_pairs.Store(folder),
        cores=None,
    )
    source = dryer_pairs.Source(tree / NAME, NAME, DIGEST)
    return dryer_pairs._forms(run, source), folder / DIGEST


def test_missing_entry_scans_the_file_and_stores_what_it_found(tmp_path: Path) -> None:
    forms, stored = _forms_of(tmp_path, TOTAL)
    data = stored.read_bytes()
    assert forms
    assert {form.file for form in forms} == {NAME}
    assert data[:4] == b"QGD1"
    assert dryer_pairs._parse(data, NAME) == forms


def test_file_without_a_block_is_stored_as_an_empty_entry(tmp_path: Path) -> None:
    forms, stored = _forms_of(tmp_path, "X = 1\n")
    assert forms == []
    assert stored.read_bytes() == EMPTY_ENTRY
