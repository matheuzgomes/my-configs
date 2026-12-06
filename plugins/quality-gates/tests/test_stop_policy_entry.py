import re
import subprocess
from pathlib import Path

from quality_gates.stop_policy import CLAIM, _entry, _lines
from quality_gates.violation import Violation

MOMENT = "2026-12-06T10:00:00+00:00"


def claim_match(text: str) -> re.Match[str]:
    match = CLAIM.match(text)
    assert match is not None
    return match


def test_entry_records_every_field_of_the_violation_under_its_own_key(repository: Path) -> None:
    violation = Violation(str(repository / "src" / "a.py"), 3, "tests-green", "message", "anchor")
    assert _entry(violation, "why", MOMENT, "s1") == {
        "date": MOMENT,
        "session": "s1",
        "repo": "repo",
        "file": "src/a.py",
        "line": 3,
        "rule": "tests-green",
        "anchor": "anchor",
        "justification": "why",
    }


def test_entry_names_the_repository_by_its_origin_remote(repository: Path) -> None:
    subprocess.run(
        ["git", "-C", str(repository), "remote", "add", "origin", "https://example.com/team/project.git"],
        check=True,
    )
    violation = Violation(str(repository / "src" / "a.py"), 3, "tests-green", "message", "anchor")
    assert _entry(violation, "why", MOMENT, "s1")["repo"] == "project"


def test_a_claim_without_a_line_covers_line_one_only() -> None:
    assert list(_lines(claim_match("- src/a.py: tests-green: why"))) == [1]
