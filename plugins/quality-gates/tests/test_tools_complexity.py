import io
import json
import subprocess
from pathlib import Path

import pytest

from quality_gates import tools


def write_report(arguments: list[str], rows: list[dict]) -> subprocess.CompletedProcess[str]:
    output = Path(arguments[arguments.index("--output") + 1])
    output.write_text(json.dumps(rows), encoding="utf-8")
    return subprocess.CompletedProcess(arguments, 0, "", "")


def test_complexity_reports_each_function_by_its_first_line(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "def a(x):\n    if x:\n        return 1\n    return 2\n\ndef b(y):\n    return y\n"
    assert tools.complexity({"m.py": source}) == {"m.py": {1: 1, 6: 0}}


def test_complexity_reads_a_report_written_in_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "def ação(x):\n    if x:\n        return 1\n    return 2\n"
    monkeypatch.setattr(io, "text_encoding", lambda encoding=None, stacklevel=2: "ascii" if encoding is None else encoding)
    assert tools.complexity({"ação.py": source}) == {"ação.py": {1: 1}}


def test_text_named_like_the_report_is_measured_like_any_other(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "def a(x):\n    if x:\n        return 1\n    return 2\n"
    assert tools.complexity({"report.json": source}) == {"report.json": {1: 1}}


def test_rows_for_a_file_not_passed_are_kept_under_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"path": "other.py", "line_start": 3, "complexity": 2}]
    monkeypatch.setattr(tools, "_run", lambda arguments, cwd, stdin=None, timeout=0: write_report(arguments, rows))
    assert tools.complexity({"m.py": "x = 1\n"}) == {"m.py": {}, "other.py": {3: 2}}


@pytest.mark.parametrize("outcome", [None, subprocess.CompletedProcess([], 1, "", "")], ids=["timed-out", "failed"])
def test_a_run_that_leaves_no_report_is_skipped(monkeypatch: pytest.MonkeyPatch, outcome: subprocess.CompletedProcess[str] | None) -> None:
    monkeypatch.setattr(tools, "_run", lambda arguments, cwd, stdin=None, timeout=0: outcome)
    assert tools.complexity({"m.py": "x = 1\n"}) is None
    assert tools.skipped() == {"complexipy"}


def test_dryer_sends_the_span_request_with_its_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sent: dict[str, object] = {}

    def fake(arguments: list[str], cwd: Path, stdin: str, timeout: int) -> subprocess.CompletedProcess[str]:
        sent.update(stdin=stdin, cwd=cwd, timeout=timeout)
        return subprocess.CompletedProcess(arguments, 0, "report\n", "")

    monkeypatch.setattr(tools, "_run", fake)
    cache = tmp_path / "cache"
    assert tools.dryer(tmp_path, [["m.py", 1, 3]], 0.5, 4, cache) == "report\n"
    assert json.loads(sent["stdin"]) == {
        "root": str(tmp_path),
        "threshold": 0.5,
        "min_lines": 4,
        "spans": [["m.py", 1, 3]],
        "cache": str(cache),
        "pin": tools.DRYER,
    }
    assert isinstance(sent["cwd"], Path)
    assert sent["timeout"] == tools.DRYER_TIMEOUT


@pytest.mark.parametrize("outcome", [None, subprocess.CompletedProcess([], 1, "pairs\n", "")], ids=["timed-out", "failed"])
def test_a_dryer_run_that_fails_is_skipped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, outcome: subprocess.CompletedProcess[str] | None) -> None:
    monkeypatch.setattr(tools, "_run", lambda arguments, cwd, stdin, timeout: outcome)
    assert tools.dryer(tmp_path, [], 0.5, 4, tmp_path / "cache") is None
    assert tools.skipped() == {"dryer"}
