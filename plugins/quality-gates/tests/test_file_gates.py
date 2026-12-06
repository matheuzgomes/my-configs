import subprocess
import sys
from pathlib import Path

import pytest

import hook
from quality_gates import file_gates

PARSES = "def total(values):\n    return sum(values)\n"
BROKEN = "def total(values:\n    return sum(values)\n"
PEP_758 = "def parse(text):\n    try:\n        return int(text)\n    except ValueError, TypeError:\n        return None\n"


def rules(before: str, after: str) -> list[str]:
    return [violation.rule for violation in file_gates.check(Path("m.py"), before, after)]


def test_breaking_a_file_that_parsed_blocks_on_syntax():
    assert rules(PARSES, BROKEN) == [file_gates.SYNTAX_RULE]


def test_a_new_file_that_does_not_parse_blocks_on_syntax():
    assert rules("", BROKEN) == [file_gates.SYNTAX_RULE]


def test_a_file_that_never_parsed_is_left_alone():
    assert rules(BROKEN, BROKEN + "\nVALUE = 1\n") == []


def test_syntax_newer_than_three_twelve_parses():
    assert rules(PARSES, PARSES + "\n\n" + PEP_758) == []


def test_an_older_python_hands_over_to_a_newer_one(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(hook.HANDED_OVER, raising=False)
    monkeypatch.setattr(sys, "version_info", (3, 12, 3))
    found = hook.newer_python()
    assert found is not None
    version = subprocess.run([found, "-c", "import sys; print(sys.version_info >= (3, 14))"], capture_output=True, text=True, check=True)
    assert version.stdout.strip() == "True"


def test_a_python_that_already_handed_over_stays(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(hook.HANDED_OVER, "1")
    monkeypatch.setattr(sys, "version_info", (3, 12, 3))
    assert hook.newer_python() is None


def test_a_new_enough_python_stays(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(hook.HANDED_OVER, raising=False)
    assert hook.newer_python() is None
