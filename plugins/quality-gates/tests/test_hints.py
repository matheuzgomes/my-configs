from pathlib import Path

from quality_gates import lint
from quality_gates.violation import Violation

NAIVE_NOW = "import datetime\n\n\ndef stamp():\n    return datetime.datetime.now()\n"
MUTABLE_DEFAULT = "def collect(items=[]):\n    return items\n"


def every_line(text: str) -> frozenset[int]:
    return frozenset(range(1, len(text.splitlines()) + 1))


def violations_of(path: Path, text: str, code: str):
    return [violation for violation in lint.lint(path, "", text, every_line(text)) if violation.rule == code]


def test_a_hinted_code_carries_its_hint(repository: Path):
    path = repository / "src" / "clock.py"
    (found,) = violations_of(path, NAIVE_NOW, "DTZ005")
    assert found.message.startswith(ruff_message(path, NAIVE_NOW, "DTZ005"))
    assert lint.HINTS["DTZ005"] in found.message


def test_an_unhinted_code_keeps_ruffs_message(repository: Path):
    path = repository / "src" / "collect.py"
    (found,) = violations_of(path, MUTABLE_DEFAULT, "B006")
    assert "B006" not in lint.HINTS
    assert found.message == ruff_message(path, MUTABLE_DEFAULT, "B006")


def test_the_hint_does_not_change_the_violation_key(repository: Path):
    path = repository / "src" / "clock.py"
    (found,) = violations_of(path, NAIVE_NOW, "DTZ005")
    plain = Violation(str(path), 5, "DTZ005", ruff_message(path, NAIVE_NOW, "DTZ005"), "return datetime.datetime.now()")
    assert found.key == plain.key


def ruff_message(path: Path, text: str, code: str) -> str:
    return next(finding.message for finding in lint.findings(path, text) if finding.code == code)
