"""The session start prints the rules and the skills it preloads."""

import subprocess
from pathlib import Path

import pytest
from preloaded import without_frontmatter

PLUGIN = Path(__file__).resolve().parent.parent


def session_start() -> str:
    done = subprocess.run(["python3", str(PLUGIN / "hooks" / "preloaded.py")], capture_output=True, text=True, check=True)
    return done.stdout


def test_the_rules_come_first() -> None:
    assert session_start().startswith("# Explore agents\n")


def test_the_preloaded_skill_comes_with_its_body_after_the_rules() -> None:
    text = session_start()
    places = [text.index(line) for line in ("# Working rules", "# The smallest complete change")]
    assert places == sorted(places)


def test_the_preloaded_skill_is_announced_as_loaded_with_its_folder() -> None:
    assert f"# Skill harmless:bonsai, already loaded: follow it, do not invoke it again\n\nIts files are in {PLUGIN}/skills/bonsai." in session_start()


def test_no_frontmatter_reaches_the_session() -> None:
    assert "\nname: " not in session_start()


@pytest.mark.parametrize(
    ("text", "body"),
    [
        ("---\nname: x\n---\n# Title\n", "# Title\n"),
        ("# Title\n\n---\n\nbody\n", "# Title\n\n---\n\nbody\n"),
        ("---\nname: x\n# Title\n", "---\nname: x\n# Title\n"),
        ("", ""),
    ],
    ids=["closed", "no-frontmatter-keeps-a-later-rule", "unclosed-is-kept-whole", "empty"],
)
def test_only_a_closed_frontmatter_at_the_top_is_left_out(text: str, body: str) -> None:
    assert without_frontmatter(text) == body
