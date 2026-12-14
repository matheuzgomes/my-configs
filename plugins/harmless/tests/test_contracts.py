"""Numbers and names the harmless plugin repeats across its rules, skills and hooks stay in step."""

import json
import re
import subprocess
from itertools import takewhile
from pathlib import Path

import pytest
from preloaded import session_text

PLUGIN = Path(__file__).resolve().parent.parent
PLUGINS = PLUGIN.parent
HOOK_CHARACTER_LIMIT = 10_000
SKILL_REFERENCE = re.compile(r"harmless:([a-z][a-z0-9-]*)")
MARGIN = re.compile(r"above (\d+)k")
SKIPPED_FOLDERS = {"mutants", "target"}
PRECEDENCE = "These rules add to `harmless:bonsai`. When one disagrees with bonsai, bonsai wins."
GLOB_LINE = re.compile(r'  - "\*\*/[^"]+"')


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
    """The default the budget hook gives the environment variable `name`."""
    script = (PLUGIN / "hooks" / "subagent-context-budget.py").read_text()
    found = re.findall(rf'"{name}", "(\d+)"', script)
    assert len(found) == 1, f"{name} has {len(found)} defaults in the script"
    return int(found[0])


def skill_text(name: str) -> str:
    """The SKILL.md of the plugin's skill `name`."""
    return (PLUGIN / "skills" / name / "SKILL.md").read_text()


def frontmatter(name: str) -> str:
    """The frontmatter of the plugin's skill `name`, without its closing line."""
    return skill_text(name).split("\n---\n")[0]


def unit_names() -> list[str]:
    """Every skill of the plugin whose frontmatter has a `paths` key: the units the unit hook enforces."""
    names = sorted(path.parent.name for path in (PLUGIN / "skills").glob("*/SKILL.md"))
    return [name for name in names if "\npaths:" in frontmatter(name)]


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


def test_the_stop_gate_recognises_the_budget_denial(tmp_path: Path) -> None:
    gate = (PLUGINS / "quality-gates" / "quality_gates" / "hooks.py").read_text()
    markers = re.findall(r'^BUDGET_REACHED = "([^"]+)"$', gate, re.MULTILINE)
    assert len(markers) == 1
    transcript = tmp_path / "agent-a1.jsonl"
    usage = {"input_tokens": 96_000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0}
    transcript.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-haiku-5-5", "usage": usage}}) + "\n", encoding="utf-8")
    payload = json.dumps({"agent_id": "a1", "tool_name": "Read", "transcript_path": str(transcript)})
    hook = subprocess.run(["python3", str(PLUGIN / "hooks" / "subagent-context-budget.py")], input=payload, capture_output=True, text=True, check=True)
    assert json.loads(hook.stdout)["hookSpecificOutput"]["permissionDecisionReason"].startswith(markers[0])


def test_every_referenced_skill_exists() -> None:
    missing = sorted(name for name in referenced_skills() if not (PLUGIN / "skills" / name / "SKILL.md").is_file())
    assert missing == []


def test_the_python_and_test_skills_are_units() -> None:
    assert {"modern-python", "writing-tests"} <= set(unit_names())


@pytest.mark.parametrize("name", unit_names())
def test_a_unit_lists_quoted_globs_that_match_from_any_folder(name: str) -> None:
    listed = frontmatter(name).partition("\npaths:\n")[2].splitlines()
    entries = list(takewhile(lambda line: line.startswith(" "), listed))
    assert entries
    assert [line for line in entries if not GLOB_LINE.fullmatch(line)] == []


@pytest.mark.parametrize("name", unit_names())
def test_a_unit_opens_by_giving_bonsai_the_last_word(name: str) -> None:
    body = skill_text(name).split("\n---\n", 1)[1]
    paragraphs = [block.strip() for block in body.split("\n\n") if block.strip()]
    assert paragraphs[1] == PRECEDENCE


def test_the_session_start_text_fits_in_one_hook_output() -> None:
    assert len(session_text(PLUGIN)) < HOOK_CHARACTER_LIMIT


def test_the_manifest_name_is_the_skill_prefix() -> None:
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "harmless"
