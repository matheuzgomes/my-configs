from pathlib import Path

import pytest

from quality_gates.config_guard import Permission, Ruling, _listing, _ruling, proposed_text, review
from quality_gates.config_rules import Change

RUFF_SELECT = '[tool.ruff.lint]\nselect = ["F", "B"]\n'
CI_REASON = "quality-gates: a CI workflow can stop a gate from running, and the guard cannot read workflows. The user approves it only if the edit weakens no check."
PARSE_REASON = "quality-gates: cannot parse pyproject.toml before or after the edit, so it cannot tell whether a gate loosens."
NINE_KEYS = ["a", "b", "c", "d", "e", "f", "g", "h", "i"]


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        pytest.param({"new_string": "N"}, "Nabc", id="test_an_edit_without_old_string_inserts_before_the_text"),
        pytest.param({"old_string": "b"}, "ac", id="test_an_edit_without_new_string_deletes_the_old_text"),
    ],
)
def test_an_edit_missing_one_string_is_applied_to_the_text(edit: dict[str, str], expected: str):
    assert proposed_text(edit, "abc") == expected


def test_a_watched_file_emptied_by_an_edit_is_judged(tmp_path: Path):
    assert review(tmp_path / "pyproject.toml", RUFF_SELECT, "") == Ruling(
        Permission.DENY,
        "quality-gates: this edit loosens a gate (tool.ruff.lint.select). Claude never loosens gate config: "
        "fix the code the gate flags, or tell the developer why the config should change.",
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(None, "XXXX", id="test_a_new_pyproject_with_unparseable_text_asks_about_the_text"),
        pytest.param("[broken\n", "[still broken\n", id="test_an_unparseable_pyproject_gives_the_parse_reason"),
    ],
)
def test_an_unparseable_pyproject_asks_with_the_parse_reason(tmp_path: Path, before: str | None, after: str):
    assert review(tmp_path / "pyproject.toml", before, after) == Ruling(Permission.ASK, PARSE_REASON)


def test_a_new_pyproject_with_valid_text_is_not_judged_unparseable(tmp_path: Path):
    assert review(tmp_path / "pyproject.toml", None, RUFF_SELECT) is None


def test_a_workflow_edit_gives_the_ci_reason(tmp_path: Path):
    workflow = tmp_path / ".github" / "workflows" / "qa.yml"
    assert review(workflow, "on: push\n", "on: pull_request\n") == Ruling(Permission.ASK, CI_REASON)


def test_a_doubtful_change_gives_the_listing_in_its_reason():
    changes = {change: [] for change in Change}
    changes[Change.UNKNOWN] = ["ruff.lint.pylint.max-args"]
    assert _ruling(changes, created=False) == Ruling(
        Permission.ASK,
        "quality-gates: cannot tell whether this edit weakens a gate (ruff.lint.pylint.max-args). The user approves it only if it does not.",
    )


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        (["alpha", "beta"], "alpha, beta"),
        (NINE_KEYS[:8], "a, b, c, d, e, f, g, h"),
        (NINE_KEYS, "a, b, c, d, e, f, g, h and 1 more"),
    ],
)
def test_the_listing_shows_at_most_eight_keys(keys: list[str], expected: str):
    assert _listing(keys) == expected


def test_the_listing_counts_the_keys_it_hides():
    assert _listing(NINE_KEYS + ["j", "k"]) == "a, b, c, d, e, f, g, h and 3 more"
