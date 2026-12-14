"""The unit hook asks for a unit's skill and for harmless:bonsai before a file the unit covers is changed."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from test_spoiler_hook import NO_SKILL, skill_call, transcript

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
REAL = HOOKS / "unit-before-edit.py"
CWD = "/work/repo"
TS = ["**/*.ts"]
PYTHON = "harmless:bonsai and harmless:modern-python"
TESTS = "harmless:bonsai and harmless:writing-tests"


def copied(folder: Path, units: dict[str, list[str]]) -> Path:
    """The path of a copy of the unit hook in folder, beside one skill per name, each with its globs as paths.

    The names are those of real skills: test_contracts.py asks every `harmless:` name in the plugin to exist.
    """
    (folder / "hooks").mkdir()
    for name in ("skill_calls.py", "unit-before-edit.py", "preloaded.py"):
        shutil.copy(HOOKS / name, folder / "hooks" / name)
    for name, globs in units.items():
        paths = "".join(["paths:\n", *(f'  - "{glob}"\n' for glob in globs)]) if globs else ""
        skill = folder / "skills" / name / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(f"---\nname: {name}\ndescription: A unit.\n{paths}---\n\n# {name}\n", encoding="utf-8")
    return folder / "hooks" / "unit-before-edit.py"


def answer(hook: Path, payload: dict[str, Any]) -> dict[str, str]:
    """What the hook prints for the payload: empty when it prints nothing."""
    done = subprocess.run(["python3", str(hook)], input=json.dumps(payload), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}


def denial(names: str, file_path: str, seen: str = "none") -> dict[str, str]:
    """What the hook prints when it denies the change of file_path until the named skills are invoked; seen lists the skills it found invoked."""
    return {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"Blocked: invoke {names} with the Skill tool before changing {file_path}; their rules apply to this file. Invoked so far: {seen}."
        ),
    }


def edit(file_path: str, session: Path) -> dict[str, Any]:
    """A PreToolUse payload of a subagent's Edit of file_path in a session whose transcript is at session: a subagent has no skill preloaded."""
    return {"tool_name": "Edit", "tool_input": {"file_path": file_path}, "cwd": CWD, "transcript_path": str(session), "agent_id": "a1"}


def main_edit(file_path: str, session: Path) -> dict[str, Any]:
    """The same Edit made by the main chat, which carries no agent_id."""
    return {key: value for key, value in edit(file_path, session).items() if key != "agent_id"}


@pytest.mark.parametrize(
    ("file_path", "names"),
    [
        pytest.param("/work/repo/app/main.py", "harmless:modern-python and harmless:writing-tests", id="python"),
        pytest.param("/work/repo/tests/test_app.py", "harmless:modern-python and harmless:writing-tests", id="python-test"),
        pytest.param("/work/repo/src/app.test.ts", "harmless:writing-tests", id="ts-test"),
    ],
)
def test_the_main_chat_owes_its_units_but_not_the_preloaded_bonsai(tmp_path: Path, file_path: str, names: str) -> None:
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(REAL, main_edit(file_path, session)) == denial(names, file_path)


def test_every_owed_unit_is_named_in_one_refusal(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS, "receipts": ["**/src/**"]})
    session = transcript(tmp_path / "session.jsonl", [skill_call("harmless:bonsai")])
    assert answer(hook, edit("/work/repo/src/a.ts", session)) == {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Blocked: invoke harmless:leash and harmless:receipts with the Skill tool before changing /work/repo/src/a.ts; "
            "their rules apply to this file. Invoked so far: bonsai."
        ),
    }


def test_skills_invoked_in_either_transcript_let_the_change_pass(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [skill_call("harmless:bonsai")])
    agent = transcript(tmp_path / "agent.jsonl", [skill_call("leash")])
    payload = {**edit("/work/repo/a.ts", session), "agent_transcript_path": str(agent)}
    assert answer(hook, payload) == {}


def test_a_unit_invoked_without_bonsai_still_owes_bonsai(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [skill_call("harmless:leash")])
    assert answer(hook, edit("/work/repo/a.ts", session)) == denial("harmless:bonsai", "/work/repo/a.ts", "leash")


def test_skills_in_the_subagents_own_transcript_beside_the_session_let_the_change_pass(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    (tmp_path / "session" / "subagents").mkdir(parents=True)
    transcript(tmp_path / "session" / "subagents" / "agent-a1.jsonl", [skill_call("harmless:bonsai"), skill_call("harmless:leash")])
    assert answer(hook, edit("/work/repo/a.ts", session)) == {}


@pytest.mark.parametrize("transcripts", [{}, {"transcript_path": "/work/gone.jsonl"}], ids=["no-key", "missing-file"])
def test_without_a_readable_transcript_the_change_passes(tmp_path: Path, transcripts: dict[str, str]) -> None:
    hook = copied(tmp_path, {"leash": TS})
    payload = {"tool_name": "Edit", "tool_input": {"file_path": "/work/repo/a.ts"}, "cwd": CWD, **transcripts}
    assert answer(hook, payload) == {}


def test_a_skill_without_paths_is_not_a_unit(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS, "plain": []})
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(hook, edit("/work/repo/web/a.ts", session)) == denial("harmless:bonsai and harmless:leash", "/work/repo/web/a.ts")


def test_a_source_edit_asks_at_once_for_the_unit_of_its_tests(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"leash": TS, "receipts": ["**/tests/**"]})
    session = transcript(tmp_path / "session.jsonl", [skill_call("harmless:bonsai")])
    assert answer(hook, edit("/work/repo/web/a.ts", session)) == denial("harmless:leash and harmless:receipts", "/work/repo/web/a.ts", "bonsai")


def test_a_file_no_unit_covers_owes_no_tests_unit(tmp_path: Path) -> None:
    hook = copied(tmp_path, {"receipts": ["**/tests/**"]})
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(hook, edit("/work/repo/web/a.ts", session)) == {}


@pytest.mark.parametrize(
    ("cwd", "file_path"),
    [
        pytest.param(CWD, "/work/repo/notes.txt", id="plain-file"),
        pytest.param("/home/tests/repo", "/home/tests/repo/src/notes.txt", id="tests-folder-above-the-working-folder"),
    ],
)
def test_a_file_no_unit_covers_passes(tmp_path: Path, cwd: str, file_path: str) -> None:
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(REAL, {**edit(file_path, session), "cwd": cwd}) == {}


@pytest.mark.parametrize(
    ("file_path", "names"),
    [
        pytest.param("/work/repo/app/main.py", f"{PYTHON} and harmless:writing-tests", id="python-source-owes-its-tests-unit-too"),
        pytest.param("/work/repo/tests/helpers.ts", TESTS, id="tests-folder"),
        pytest.param("/work/repo/test_app.rb", TESTS, id="test-prefix"),
        pytest.param("/work/repo/pkg/app_test.go", TESTS, id="test-suffix"),
        pytest.param("/work/repo/src/app.test.ts", TESTS, id="dot-test"),
        pytest.param("/work/repo/src/app.spec.ts", TESTS, id="dot-spec"),
        pytest.param("/work/repo/tests/test_app.py", f"{PYTHON} and harmless:writing-tests", id="python-test"),
    ],
)
def test_the_units_of_this_plugin_cover_python_and_test_files(tmp_path: Path, file_path: str, names: str) -> None:
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(REAL, edit(file_path, session)) == denial(names, file_path)


@pytest.mark.parametrize("cwd", [{"cwd": CWD}, {}], ids=["outside-the-working-folder", "no-working-folder"])
def test_a_file_outside_the_working_folder_is_matched_by_its_full_path(tmp_path: Path, cwd: dict[str, str]) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    payload = {"tool_name": "Write", "tool_input": {"file_path": "/elsewhere/a.ts"}, "transcript_path": str(session), "agent_id": "a1", **cwd}
    assert answer(hook, payload) == denial("harmless:bonsai and harmless:leash", "/elsewhere/a.ts")


@pytest.mark.parametrize(
    "tool_input",
    [{}, {"tool_input": {}}, {"tool_input": {"file_path": ""}}],
    ids=["no-tool-input", "no-file-path", "empty-file-path"],
)
def test_a_call_that_names_no_file_passes(tmp_path: Path, tool_input: dict[str, Any]) -> None:
    session = transcript(tmp_path / "session.jsonl", [NO_SKILL])
    assert answer(REAL, {"tool_name": "Edit", "cwd": CWD, "transcript_path": str(session), **tool_input}) == {}


def answer_at_home(hook: Path, payload: dict[str, Any], home: Path) -> dict[str, str]:
    """What the hook prints for the payload when the user's home folder is home."""
    done = subprocess.run(
        ["python3", str(hook)], input=json.dumps(payload), capture_output=True, text=True, check=True, env={**os.environ, "HOME": str(home)}
    )
    return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}


def settings(folder: Path, name: str, text: str) -> None:
    """Writes text as the settings file name under folder/.claude."""
    path = folder / ".claude" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("where", "name", "key", "value", "called"),
    [
        pytest.param("home", "settings.json", "leash", "off", "harmless:bonsai", id="user-off"),
        pytest.param("repo", "settings.json", "harmless:leash", "user-invocable-only", "harmless:bonsai", id="project-hidden"),
        pytest.param("repo", "settings.local.json", "leash", "off", "harmless:bonsai", id="local-off"),
        pytest.param("repo", "settings.json", "bonsai", "off", "harmless:leash", id="bonsai-off"),
    ],
)
def test_a_skill_turned_off_for_the_model_is_not_owed(tmp_path: Path, where: str, name: str, key: str, value: str, called: str) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [skill_call(called)])
    settings(tmp_path / where, name, json.dumps({"skillOverrides": {key: value}}))
    payload = {**edit(str(tmp_path / "repo" / "a.ts"), session), "cwd": str(tmp_path / "repo")}
    assert answer_at_home(hook, payload, tmp_path / "home") == {}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('{"skillOverrides": {"leash": "name-only"}}', id="name-only"),
        pytest.param('{"skillOverrides": {"leash": "on"}}', id="on"),
        pytest.param('{"skillOverrides": ["leash"]}', id="not-a-table"),
        pytest.param("{not json", id="unreadable"),
    ],
)
def test_a_skill_the_model_still_sees_is_owed(tmp_path: Path, text: str) -> None:
    hook = copied(tmp_path, {"leash": TS})
    session = transcript(tmp_path / "session.jsonl", [skill_call("harmless:bonsai")])
    settings(tmp_path / "repo", "settings.json", text)
    file_path = str(tmp_path / "repo" / "a.ts")
    payload = {**edit(file_path, session), "cwd": str(tmp_path / "repo")}
    assert answer_at_home(hook, payload, tmp_path / "home") == denial("harmless:leash", file_path, "bonsai")
