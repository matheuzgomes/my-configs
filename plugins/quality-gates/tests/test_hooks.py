import hashlib
import io
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

import hook as hook_script
from quality_gates import client_build, hooks, primer, runtime, suite, trace, working_run
from quality_gates.state import Session
from quality_gates.stop_policy import Verdict, decide

pytestmark = pytest.mark.usefixtures("analyzer_memo")
from tests.support import hook, hook_process

PLUGIN = Path(__file__).parents[1]
CLEAN = "def total(values):\n    return sum(values)\n"
COMMENTED = "def total(values):\n    # add them up\n    return sum(values)\n"


def edit_payload(path: Path, before: str | None, after: str, agent: str | None = None) -> dict:
    payload: dict = {
        "session_id": "s1",
        "tool_name": "Write",
        "tool_input": {"file_path": str(path), "content": after},
        "tool_response": {"filePath": str(path), "originalFile": before},
    }
    if agent:
        payload["agent_id"] = agent
    return payload


def edit(path: Path, before: str | None, after: str, agent: str | None = None) -> dict | None:
    path.write_text(after, encoding="utf-8")
    return hook("post-edit", edit_payload(path, before, after, agent))


def stop_payload(agent: str | None = None, reply: str = "") -> dict:
    payload: dict = {"session_id": "s1", "transcript_path": "", "last_assistant_message": reply}
    if agent:
        payload["agent_id"] = agent
    return payload


def stop(agent: str | None = None, reply: str = "") -> dict | None:
    return hook("stop", stop_payload(agent, reply))


def test_the_policy_counts_blocks_without_progress():
    record: dict = {}
    verdicts = []
    for _ in range(2):
        decision = decide(record, ["k1"])
        verdicts.append(decision.verdict)
        record = decision.record
    assert verdicts == [Verdict.JUSTIFY, Verdict.RELEASE]


def test_one_blocked_stop_saves_the_violation_key_with_its_first_sighting(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", CLEAN, COMMENTED)
    assert stop(reply="m.py:2: no-comments: the client asked for it")["decision"] == "block"
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert [(key.split("\x1f")[1], seen) for key, seen in session["stops"]["main"]["seen"].items()] == [("no-comments", 1)]


def test_a_clean_edit_passes_and_a_comment_blocks(repository: Path):
    path = repository / "src" / "m.py"
    assert edit(path, None, CLEAN) is None
    answer = edit(path, CLEAN, COMMENTED)
    assert answer["decision"] == "block"
    assert "no-comments" in answer["reason"]


def test_a_file_outside_a_repository_is_not_gated(tmp_path: Path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    path = scratch / "probe.py"
    assert edit(path, None, COMMENTED) is None
    assert stop() is None


def test_an_ignored_python_file_is_neither_checked_nor_remembered(repository: Path, plugin_data: Path):
    (repository / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    path = repository / "scratch" / "m.py"
    path.parent.mkdir()
    assert edit(path, CLEAN, COMMENTED) is None
    assert not (plugin_data / "sessions" / "s1.json").exists()


def test_an_edit_without_the_original_rebuilds_it_from_the_patch(repository: Path):
    path = repository / "src" / "m.py"
    after = COMMENTED + "\n\nVALUE = 1\n"
    path.write_text(after, encoding="utf-8")
    hunk = {"oldStart": 1, "oldLines": 3, "newStart": 1, "newLines": 6, "lines": [f" {line}" for line in COMMENTED.splitlines()] + ["+", "+", "+VALUE = 1"]}
    payload = {
        "session_id": "s1",
        "tool_name": "Edit",
        "tool_input": {"file_path": str(path)},
        "tool_response": {"filePath": str(path), "originalFile": None, "structuredPatch": [hunk]},
    }
    assert hook("post-edit", payload) is None


def test_an_unused_import_waits_for_the_stop(repository: Path):
    path = repository / "src" / "m.py"
    assert edit(path, CLEAN, "import os\n\n\n" + CLEAN) is None
    answer = stop()
    assert answer["decision"] == "block"
    assert "F401" in answer["reason"]


def test_the_session_baseline_is_the_first_original(repository: Path):
    path = repository / "src" / "m.py"
    edit(path, CLEAN, COMMENTED)
    answer = edit(path, COMMENTED, COMMENTED + "\n\nVALUE = 1\n")
    assert "no-comments" in answer["reason"]


def test_the_second_stop_releases_and_logs_and_the_release_holds(repository: Path, plugin_data: Path):
    path = repository / "src" / "m.py"
    edit(path, CLEAN, COMMENTED)
    answers = [stop(reply="src/m.py:2: no-comments: the client asked for it") for _ in range(2)]
    assert answers[0]["decision"] == "block"
    assert answers[0]["reason"].startswith("quality-gates blocked this stop:\n")
    assert answers[0]["reason"].endswith(
        "Fix each one. When the task is done and one still cannot be fixed, end your reply with one line per violation, "
        "`path: rule: why it stays`; the next stop lets it through. "
        "While the task still has steps left, keep working: the next stop asks again."
    )
    assert "systemMessage" in answers[1]
    logged = [json.loads(line) for line in (plugin_data / "released.jsonl").read_text().splitlines()]
    assert [(entry["rule"], entry["justification"]) for entry in logged] == [("no-comments", "the client asked for it")]
    assert stop() is None
    assert edit(path, COMMENTED, COMMENTED + "\n\nVALUE = 1\n") is None


def test_a_stop_with_no_change_since_the_last_allowed_one_skips_the_judgment(repository: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    assert stop() is None
    path.write_text(COMMENTED, encoding="utf-8")
    assert stop() is None


def test_a_change_after_an_allowed_stop_is_judged_again(repository: Path):
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    assert stop() is None
    path.write_text(COMMENTED, encoding="utf-8")
    edit(repository / "src" / "other.py", None, CLEAN)
    assert stop()["decision"] == "block"


def test_a_subagent_answers_only_for_its_own_files(repository: Path):
    mine, theirs = repository / "src" / "mine.py", repository / "src" / "theirs.py"
    edit(mine, None, CLEAN, agent="a1")
    edit(theirs, None, COMMENTED)
    assert stop(agent="a1") is None
    assert stop()["decision"] == "block"


def test_the_pre_edit_guard_denies_loosening(repository: Path):
    config = repository / "ruff.toml"
    config.write_text('[lint]\nselect = ["F"]\n', encoding="utf-8")
    payload = {"tool_name": "Edit", "tool_input": {"file_path": str(config), "old_string": '["F"]', "new_string": "[]"}}
    answer = hook("pre-edit", payload)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_file_moved_with_its_old_comment_does_not_block_the_stop(repository: Path):
    legacy = repository / "src" / "m.py"
    legacy.write_text(COMMENTED, encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"], check=True)
    legacy.unlink()
    assert edit(repository / "src" / "moved.py", "", COMMENTED) is None
    assert stop() is None


@pytest.mark.parametrize(("mode", "event"), [("session-start", "SessionStart"), ("subagent-start", "SubagentStart")])
def test_the_primer_hooks_answer_with_the_primer(mode: str, event: str):
    answer = hook(mode, {"hook_event_name": event})
    assert answer["hookSpecificOutput"]["hookEventName"] == event
    assert answer["hookSpecificOutput"]["additionalContext"].startswith(primer.TITLE)


def test_importing_the_hook_loads_no_quality_gates_module():
    code = "import json, sys; import hook; print(json.dumps([name for name in sys.modules if name.startswith('quality_gates')]))"
    done = subprocess.run(
        [sys.executable, "-P", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env=os.environ | {"PYTHONPATH": str(PLUGIN)},
    )
    assert json.loads(done.stdout) == []


def bash(repository: Path, command: str, stdout: str) -> dict | None:
    payload = {
        "session_id": "s1",
        "cwd": str(repository),
        "tool_use_id": "t1",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": stdout, "stderr": ""},
    }
    return hook("post-bash", payload)


def test_the_stop_waits_for_a_green_run_after_the_last_change(repository: Path):
    (repository / "tests").mkdir()
    (repository / "tests" / "test_m.py").write_text("def test_one():\n    assert 1\n", encoding="utf-8")
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    answer = stop()
    assert "tests-green" in answer["reason"]
    bash(repository, "uv run pytest -q", "1 passed in 0.01s")
    assert stop() is None


def test_session_start_prunes_stale_session_files(plugin_data: Path):
    sessions = plugin_data / "sessions"
    sessions.mkdir(parents=True)
    stale, fresh = sessions / "old.json", sessions / "new.json"
    stale.write_text("{}", encoding="utf-8")
    fresh.write_text("{}", encoding="utf-8")
    fifteen_days_ago = time.time() - 15 * 86_400
    os.utime(stale, (fifteen_days_ago, fifteen_days_ago))
    payload = {"hook_event_name": "SessionStart"}
    assert hooks.run("session-start", payload) == primer.session_start(payload)
    assert not stale.exists()
    assert fresh.exists()


def test_a_blocked_stop_logs_its_rule_counts(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", CLEAN, COMMENTED)
    assert stop()["decision"] == "block"
    logged = [json.loads(line) for line in (plugin_data / "blocks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(logged) == 1
    assert logged[0]["verdict"] == "justify"
    assert logged[0]["rules"] == {"no-comments": 1}


def test_a_clean_stop_logs_no_block(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    assert stop() is None
    assert not (plugin_data / "blocks.jsonl").exists()


def test_every_hook_call_has_a_budget_inside_its_timeout():
    config = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    calls = [entry for groups in config["hooks"].values() for group in groups for entry in group["hooks"]]
    assert calls
    for entry in calls:
        event = re.search(r'bin/hook"\s+(\S+)$', entry["command"]).group(1)
        assert event in hooks.BUDGETS
        assert hooks.BUDGETS[event] + 20 <= entry["timeout"]


def script_process(args: list[str], stdin: str, code: str = "import hook; hook.main()") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-P", "-c", code, *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=os.environ | {"PYTHONPATH": str(PLUGIN), hook_script.HANDED_OVER: "1"},
    )


def test_an_unknown_event_passes_with_a_system_message_and_a_logged_traceback(plugin_data: Path):
    done = script_process(["no-such-event"], "{}")
    assert done.returncode == 0
    answer = json.loads(done.stdout)
    assert "no-such-event" in answer["systemMessage"]
    assert "passed without checking" in answer["systemMessage"]
    log = (plugin_data / "errors.log").read_text(encoding="utf-8")
    assert "Traceback" in log
    assert "KeyError" in log


@pytest.mark.e2e
def test_stdin_that_is_not_json_is_reported():
    done = script_process(["post-edit"], "not json")
    assert done.returncode == 0
    assert "JSONDecodeError" in json.loads(done.stdout)["systemMessage"]


def test_an_import_failure_is_reported():
    code = "import sys; sys.modules['quality_gates.hooks'] = None; import hook; hook.main()"
    done = script_process(["stop"], "{}", code=code)
    assert done.returncode == 0
    assert "ModuleNotFoundError" in json.loads(done.stdout)["systemMessage"]


@pytest.mark.parametrize(
    ("event", "asks"),
    [("pre-edit", True), ("pre-bash", True), ("pre-agent", True), ("stop", False), ("post-edit", False)],
)
def test_a_crash_asks_the_user_before_a_tool_call_and_passes_any_other_event(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], event: str, *, asks: bool
) -> None:
    def boom(_payload: dict) -> dict | None:
        raise RuntimeError("boom")

    monkeypatch.setattr(hook_script, "newer_python", lambda: None)
    monkeypatch.setitem(hooks.HANDLERS, event, boom)
    monkeypatch.setattr(sys, "argv", ["hook.py", event])
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    hook_script.main()
    answer = json.loads(capsys.readouterr().out)
    outcome = "the action needs the user's approval" if asks else "this event passed without checking"
    assert f"quality-gates crashed on {event} (RuntimeError: boom), so {outcome}; " in answer["systemMessage"]
    decision = {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": answer["systemMessage"]}
    assert answer.get("hookSpecificOutput") == (decision if asks else None)


def crash_on(event: str, payload: dict, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def boom(_payload: dict) -> dict | None:
        raise RuntimeError("boom")

    with monkeypatch.context() as patched:
        patched.setattr(hook_script, "newer_python", lambda: None)
        patched.setitem(hooks.HANDLERS, event, boom)
        patched.setattr(sys, "argv", ["hook.py", event])
        patched.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        hook_script.main()
    capsys.readouterr()


def test_a_file_whose_post_edit_crashed_is_judged_at_the_stop(
    repository: Path, plugin_data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = repository / "src" / "m.py"
    path.write_text(COMMENTED, encoding="utf-8")
    crash_on("post-edit", edit_payload(path, None, COMMENTED), monkeypatch, capsys)
    assert "no-comments" in stop()["reason"]


def test_a_crash_on_a_shell_command_is_listed_as_not_checked(
    repository: Path, plugin_data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    crash_on("post-bash", {"session_id": "s1", "cwd": str(repository), "tool_input": {"command": "make"}}, monkeypatch, capsys)
    assert trace.block(repository) == "## Quality gates\nNot checked:\n- .: not-checked — quality-gates crashed on post-bash (RuntimeError)"


def test_a_failure_while_recording_a_crash_is_logged(
    repository: Path, plugin_data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(_event: str, _payload: dict, _note: str) -> None:
        raise ValueError("the record broke")

    monkeypatch.setattr(hooks, "after_crash", broken)
    crash_on("post-bash", {"session_id": "s1", "cwd": str(repository), "tool_input": {"command": "make"}}, monkeypatch, capsys)
    assert "the record broke" in (plugin_data / "errors.log").read_text(encoding="utf-8")


def test_a_handover_child_that_exits_non_zero_is_reported(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(hook_script, "newer_python", lambda: "/opt/python3.14")
    monkeypatch.setattr(hook_script.subprocess, "run", lambda *_args, **_kwargs: subprocess.CompletedProcess([], 3))
    monkeypatch.setattr(sys, "argv", ["hook.py", "stop"])
    hook_script.main()
    message = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "code 3" in message
    assert "passed without checking" in message


def test_a_handover_that_cannot_start_is_reported(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def cannot_start(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise OSError("no such file")

    monkeypatch.setattr(hook_script, "newer_python", lambda: "/opt/python3.14")
    monkeypatch.setattr(hook_script.subprocess, "run", cannot_start)
    monkeypatch.setattr(sys, "argv", ["hook.py", "stop"])
    hook_script.main()
    message = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "could not start" in message
    assert "passed without checking" in message


def test_a_crash_is_reported_when_the_log_cannot_be_written(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path):
    blocker = tmp_path / "blocker"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(blocker))
    monkeypatch.setattr(hook_script, "newer_python", lambda: None)
    monkeypatch.setattr(sys, "argv", ["hook.py", "no-such-event"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    hook_script.main()
    assert "KeyError" in json.loads(capsys.readouterr().out)["systemMessage"]


def test_two_crashes_in_a_row_leave_no_handler_and_keep_only_the_last_traceback(monkeypatch: pytest.MonkeyPatch, plugin_data: Path):
    def boom(_payload: dict) -> dict | None:
        raise RuntimeError("boom")

    monkeypatch.setattr(hook_script, "newer_python", lambda: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    monkeypatch.setattr(sys, "argv", ["hook.py", "no-such-event"])
    hook_script.main()
    monkeypatch.setitem(hooks.HANDLERS, "stop", boom)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    monkeypatch.setattr(sys, "argv", ["hook.py", "stop"])
    hook_script.main()
    assert logging.getLogger("quality-gates").handlers == []
    log = (plugin_data / "errors.log").read_text(encoding="utf-8")
    assert "RuntimeError: boom" in log
    assert "KeyError" not in log
    assert "Traceback" in log


def test_a_run_without_a_cwd_is_kept_under_no_repository():
    record = Session()
    suite.record_run(record, {"session_id": "s", "tool_input": {"command": "pytest -q"}, "tool_response": {"stdout": "3 passed in 0.1s", "stderr": ""}})
    assert record.tested[""]["green"] is True


def test_a_second_stop_without_a_line_for_the_soft_violation_blocks_and_releases_nothing(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", CLEAN, COMMENTED)
    answers = [stop(), stop()]
    assert answers[1]["decision"] == "block"
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert session["released"] == []
    assert not (plugin_data / "released.jsonl").exists()


def test_an_edit_is_counted_as_a_change_of_its_repository(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", None, CLEAN)
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert session["edited_in"] == {str(repository): {"main": 1}}


def test_an_edit_inside_a_project_folder_is_counted_as_a_change_of_that_project(repository: Path, plugin_data: Path):
    (repository / "pkg").mkdir()
    (repository / "pkg" / "pyproject.toml").write_text("[project]\nname = 'pkg'\n", encoding="utf-8")
    edit(repository / "pkg" / "m.py", None, CLEAN)
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert session["edited_in"] == {str(repository / "pkg"): {"main": 1}}


def quiet_user_prompt(payload: dict) -> None:
    return None


def test_run_starts_each_event_without_a_check_skipped_before(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(hooks.HANDLERS, "user-prompt", quiet_user_prompt)
    hooks.tools.skip("x")
    answer = hooks.run("user-prompt", {"session_id": "s1"})
    assert answer is None


def test_run_forgets_the_memoized_analyzer_runs_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(hooks.HANDLERS, "user-prompt", quiet_user_prompt)
    working_run._MEMO.set({})
    hooks.run("user-prompt", {"session_id": "s1"})
    assert working_run._MEMO.get() is None


def test_session_start_builds_the_client_from_the_plugin_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    hooks.session_start({"session_id": "s1", "cwd": str(tmp_path)})
    assert (runtime.folder(tmp_path, hooks.SOURCE.parent.parent) / client_build.DIGEST).read_bytes().decode() == hashlib.sha256(hooks.SOURCE.read_bytes()).hexdigest()


@pytest.mark.e2e
def test_a_clean_edit_passes_and_a_comment_blocks_through_the_process(repository: Path):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    assert hook_process("post-edit", edit_payload(path, None, CLEAN)) is None
    path.write_text(COMMENTED, encoding="utf-8")
    answer = hook_process("post-edit", edit_payload(path, CLEAN, COMMENTED))
    assert answer["decision"] == "block"
    assert "no-comments" in answer["reason"]


@pytest.mark.e2e
def test_a_clean_stop_logs_no_block_through_the_process(repository: Path, plugin_data: Path):
    path = repository / "src" / "m.py"
    path.write_text(CLEAN, encoding="utf-8")
    hook_process("post-edit", edit_payload(path, None, CLEAN))
    assert hook_process("stop", stop_payload()) is None
    assert not (plugin_data / "blocks.jsonl").exists()


@pytest.mark.e2e
def test_the_pre_edit_guard_denies_loosening_through_the_process(repository: Path):
    config = repository / "ruff.toml"
    config.write_text('[lint]\nselect = ["F"]\n', encoding="utf-8")
    payload = {"tool_name": "Edit", "tool_input": {"file_path": str(config), "old_string": '["F"]', "new_string": "[]"}}
    answer = hook_process("pre-edit", payload)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.e2e
def test_the_primer_hooks_answer_with_the_primer_through_the_process():
    answer = hook_process("session-start", {"hook_event_name": "SessionStart"})
    assert answer["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert answer["hookSpecificOutput"]["additionalContext"].startswith(primer.TITLE)
