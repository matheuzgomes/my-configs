import string
import struct
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from quality_gates import dryer_pairs

Row = tuple[int, int, int, list[int]]


def blob(language: bytes, rows: list[Row]) -> bytes:
    parts: list[bytes] = [dryer_pairs.MAGIC, bytes([len(language)]), language]
    for start, end, nodes, values in rows:
        parts.append(dryer_pairs.ROW.pack(start, end, nodes, len(values)))
        parts.append(struct.pack(f"<{len(values)}q", *values))
    return b"".join(parts)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "not a dryer cache entry"),
        (b"QGD1", "not a dryer cache entry"),
        (b"XXXX\x00", "not a dryer cache entry"),
        (b"QGD1\x03ab", "short dryer cache entry"),
    ],
)
def test_malformed_entry_is_refused_with_its_message(data: bytes, message: str) -> None:
    with pytest.raises(ValueError) as caught:
        dryer_pairs._parse(data, "src/a.py")
    assert str(caught.value) == message


def test_every_row_decodes_to_its_own_form() -> None:
    data = blob(b"py", [(1, 5, 3, [7, -2]), (6, 9, 4, [11])])
    assert dryer_pairs._parse(data, "src/a.py") == [
        dryer_pairs.Form("src/a.py", "py", 1, 5, 3, frozenset({7, -2})),
        dryer_pairs.Form("src/a.py", "py", 6, 9, 4, frozenset({11})),
    ]


def test_scan_reports_each_warning_on_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(dryer_pairs, "scan_files", lambda *_: ([], ["src/a.clj:unbalanced brackets"]))
    assert dryer_pairs._scan([], tmp_path, 6) == {}
    assert capsys.readouterr().err == "dryer: src/a.clj:unbalanced brackets\n"


def test_pool_returns_one_result_per_batch(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("def total(start, step):\n    return start + step\n", encoding="utf-8")
    batches = [[(root / "src" / "a.py", "digest-a")]]
    assert len(dryer_pairs._pooled(batches, 2, root, 6, tmp_path / "cache")) == 1


@settings(max_examples=200)
@given(
    language=st.text(alphabet=string.ascii_lowercase, max_size=20),
    rows=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=2**31 - 1),
            st.integers(min_value=0, max_value=2**31 - 1),
            st.integers(min_value=0, max_value=2**31 - 1),
            st.frozensets(st.integers(min_value=-(2**63), max_value=2**63 - 1), max_size=5),
        ),
        max_size=8,
    ),
)
def test_every_encoded_form_is_parsed_back_in_order(language: str, rows: list[tuple[int, int, int, frozenset[int]]]) -> None:
    data = blob(language.encode(), [(start, end, nodes, sorted(hashes)) for start, end, nodes, hashes in rows])
    expected = [dryer_pairs.Form("src/a.py", language, start, end, nodes, hashes) for start, end, nodes, hashes in rows]
    assert dryer_pairs._parse(data, "src/a.py") == expected


def test_entry_cut_inside_its_last_record_is_refused_by_the_struct_error() -> None:
    data = blob(b"py", [(1, 2, 3, [4, 5])])
    with pytest.raises(struct.error, match="requires a buffer"):
        dryer_pairs._parse(data[:-3], "src/a.py")
