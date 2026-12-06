"""Numbers and names the harmless plugin repeats across its rules, skills and hooks stay in step."""

import json
import re
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
PLUGINS = PLUGIN.parent
HOOK_CHARACTER_LIMIT = 10_000
SKILL_REFERENCE = re.compile(r"harmless:([a-z][a-z0-9-]*)")
MARGIN = re.compile(r"above (\d+)k")
SKIPPED_FOLDERS = {"mutants", "target"}


def hook_commands() -> list[str]:
    """Every command the plugin's hooks.json runs."""
    config = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
    return [hook["command"] for groups in config["hooks"].values() for group in groups for hook in group["hooks"]]


def budget(name: str) -> int:
    """The value hooks.json gives the environment variable `name`."""
    found = {int(match) for command in hook_commands() for match in re.findall(rf"\b{name}=(\d+)", command)}
    assert len(found) == 1, f"{name} has {len(found)} values in hooks.json"
    return found.pop()


def script_default(name: str) -> int:
    """The default the budget script gives the environment variable `name`."""
    script = (PLUGIN / "hooks" / "subagent-context-budget.sh").read_text()
    found = re.findall(rf"\$\{{{name}:-(\d+)\}}", script)
    assert len(found) == 1, f"{name} has {len(found)} defaults in the script"
    return int(found[0])


def skill_text(name: str) -> str:
    """The SKILL.md of the plugin's skill `name`."""
    return (PLUGIN / "skills" / name / "SKILL.md").read_text()


def referenced_skills() -> set[str]:
    """Every skill named `harmless:<skill>` in any text file of any plugin, this one included."""
    names: set[str] = set()
    for path in PLUGINS.rglob("*"):
        parts = path.relative_to(PLUGINS).parts
        skipped = any(part.startswith(".") or part in SKIPPED_FOLDERS for part in parts[:-1])
        if path.suffix in {".md", ".py", ".json"} and path.is_file() and not skipped:
            names |= set(SKILL_REFERENCE.findall(path.read_text(errors="ignore")))
    return names


@pytest.mark.parametrize("skill", ["leash", "receipts"])
def test_the_haiku_budget_of_the_hook_is_the_slice_size_the_skills_name(skill: str) -> None:
    thousands = budget("SUBAGENT_CONTEXT_BUDGET_HAIKU") // 1000
    assert re.search(rf"\b{thousands}k\b", skill_text(skill))


@pytest.mark.parametrize("name", ["SUBAGENT_CONTEXT_BUDGET", "SUBAGENT_CONTEXT_BUDGET_HAIKU"])
def test_the_script_default_is_the_budget_hooks_json_sets(name: str) -> None:
    assert script_default(name) == budget(name)


def test_the_correction_margin_is_one_number_below_the_slice_budget() -> None:
    margins = [MARGIN.findall(skill_text(skill)) for skill in ["leash", "receipts"]]
    assert [len(found) for found in margins] == [1, 1]
    assert margins[0] == margins[1]
    assert int(margins[0][0]) * 1000 < budget("SUBAGENT_CONTEXT_BUDGET_HAIKU")


def test_every_referenced_skill_exists() -> None:
    missing = sorted(name for name in referenced_skills() if not (PLUGIN / "skills" / name / "SKILL.md").is_file())
    assert missing == []


def test_the_rules_fit_in_one_session_start_context() -> None:
    size = sum(len(path.read_text()) for path in (PLUGIN / "rules").glob("*.md"))
    assert size < HOOK_CHARACTER_LIMIT


def test_the_manifest_name_is_the_skill_prefix() -> None:
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "harmless"
