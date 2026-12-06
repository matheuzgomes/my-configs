import json
import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import reports, stop_policy, trace
from test_hooks import CLEAN, COMMENTED, edit, hook, stop
from tests.inprocess import run_pytest

pytestmark = pytest.mark.usefixtures("analyzer_memo")

REPLY = "src/m.py:2: no-comments: the client asked for it"
LET_THROUGH = "Let through without a fix:"
STILL_OPEN = "Still open when the session ended:"
UNREVIEWED = "changed after the session's last allowed design review; no review covers it"
CALC = "def add(a, b):\n    return a + b\n"
BROKEN_CALC = "def add(a, b):\n    return a - b\n"
COMMENTED_BROKEN_CALC = "def add(a, b):\n    # subtract instead\n    return a - b\n"
PASSING_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
CALC_REPLY = "calc.py:2: no-comments: the client asked for it"
NEXT_REPLY = "src/n.py:2: no-comments: the client asked for it too"
NEW_FAILURE = "tests-new-failure"
FAILURE_REPLY = "tests/test_calc.py: tests-new-failure: the subagent's own test run shows it"


@pytest.fixture
def transcript(tmp_path: Path) -> Path:
    path = tmp_path / "main.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n", encoding="utf-8")
    return path


def review(transcript: Path, report: str) -> dict | None:
    payload = {
        "session_id": "s1",
        "agent_id": "r1",
        "agent_type": "quality-gates:design-reviewer",
        "transcript_path": str(transcript),
        "last_assistant_message": report,
    }
    return hook("stop", payload)


def command(repository: Path, text: str, stdout: str = "") -> dict:
    return {
        "session_id": "s1",
        "cwd": str(repository),
        "tool_use_id": "t1",
        "tool_name": "Bash",
        "tool_input": {"command": text},
        "tool_response": {"stdout": stdout, "stderr": ""},
    }


def commit(repository: Path) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--allow-empty",
            "-qm",
            "base",
        ],
        check=True,
    )


def two_stops(repository: Path, agent: str | None = None) -> list[dict | None]:
    edit(repository / "src" / "m.py", CLEAN, COMMENTED, agent=agent)
    return [stop(agent=agent, reply=REPLY) for _ in range(2)]


@pytest.mark.parametrize(
    "agent",
    [pytest.param(None, id="a_release_lands_in_the_trace_with_its_justification"), pytest.param("a1", id="a_release_by_a_subagent_lands_in_the_trace")],
)
def test_a_release_lands_in_the_trace_with_its_justification(repository: Path, agent: str | None):
    two_stops(repository, agent=agent)
    assert trace.block(repository) == (
        "## Quality gates\n"
        f"{LET_THROUGH}\n"
        "- src/m.py: no-comments — the client asked for it"
    )


def test_a_pull_request_without_the_block_is_denied_and_one_with_it_passes(repository: Path):
    two_stops(repository)
    block = trace.block(repository)
    denied = hook("pre-bash", command(repository, 'gh pr create --title t --body "nothing"'))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert block in denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert hook("pre-bash", command(repository, f'gh pr create --title t --body "{block}"')) is None


def test_a_pull_request_from_outside_a_repository_is_gated_by_the_session_repositories(repository: Path, tmp_path: Path):
    two_stops(repository)
    from_scratch = {**command(repository, "gh pr create --title t --body x"), "cwd": str(tmp_path)}
    denied = hook("pre-bash", from_scratch)
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    body = tmp_path / "body.md"
    body.write_text(trace.block(repository), encoding="utf-8")
    named = {**command(repository, f"cd {repository} && gh pr create --title t --body-file {body}"), "cwd": str(tmp_path)}
    assert hook("pre-bash", named) is None


def test_a_git_push_is_never_denied_while_a_block_is_owed(repository: Path):
    two_stops(repository)
    assert LET_THROUGH in trace.block(repository)
    assert hook("pre-bash", command(repository, "git push origin HEAD")) is None


def test_a_new_branch_after_a_pull_request_owes_no_block(repository: Path):
    commit(repository)
    two_stops(repository)
    denied = hook("pre-bash", command(repository, "gh pr create --title t --body x"))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    pull = "https://github.com/o/r/pull/7\n"
    hook("post-bash", command(repository, "gh pr create --title t --body x", pull))
    subprocess.run(["git", "-C", str(repository), "checkout", "-q", "-b", "other"], check=True)
    assert hook("pre-bash", command(repository, "gh pr create --title t --body x")) is None


def test_a_stop_blocked_for_the_missing_review_is_still_open_in_the_trace(repository: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")
    edit(repository / "src" / "m.py", None, CLEAN)
    assert stop()["decision"] == "block"
    block = trace.block(repository)
    assert STILL_OPEN in block
    assert "src/m.py: design-review" in block


def test_a_finished_review_clears_the_open_entries(repository: Path, transcript: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")
    edit(repository / "src" / "m.py", None, CLEAN)
    assert stop()["decision"] == "block"
    assert STILL_OPEN in trace.block(repository)
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    assert stop() is None
    assert trace.block(repository) == ""


def test_a_change_after_two_reviews_is_listed_as_let_through(repository: Path, transcript: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")
    path = repository / "src" / "m.py"
    edit(path, None, CLEAN)
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    review(transcript, "## Checked\nPrivacy, contracts, design.")
    edit(path, CLEAN, CLEAN + "\n\nVALUE = 1\n")
    assert stop() is None
    assert trace.block(repository) == (
        "## Quality gates\n"
        f"{LET_THROUGH}\n"
        f"- src/m.py: design-review — {UNREVIEWED}"
    )


def test_a_full_release_says_the_pull_request_must_show_them(repository: Path, plugin_data: Path):
    answers = two_stops(repository)
    assert answers[1] == {
        "systemMessage": f"quality-gates let 1 violation(s) through after 1 blocks without progress; logged in {plugin_data / 'released.jsonl'}; the pull request must show them"
    }


def test_a_violation_introduced_after_a_block_does_not_restart_the_first_one(repository: Path, plugin_data: Path):
    edit(repository / "src" / "m.py", CLEAN, COMMENTED)
    assert stop(reply=REPLY)["decision"] == "block"
    edit(repository / "src" / "n.py", CLEAN, COMMENTED)
    second = stop(reply=f"{REPLY}\n{NEXT_REPLY}")
    assert second["decision"] == "block"
    assert second["reason"].startswith("quality-gates blocked this stop:\n")
    assert "src/n.py" in second["reason"]
    assert "src/m.py" not in second["reason"]
    assert second["reason"].endswith(f"1 other violation(s) were let through and logged in {plugin_data / 'released.jsonl'}.")
    assert trace.block(repository) == (
        "## Quality gates\n"
        f"{LET_THROUGH}\n"
        "- src/m.py: no-comments — the client asked for it"
    )


def git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *arguments],
        check=True,
    )


@pytest.fixture
def project(repository: Path) -> Path:
    files = {".gitignore": ".venv/\n__pycache__/\n", "calc.py": CALC, "tests/test_calc.py": PASSING_TEST, "conftest.py": ""}
    for name, text in files.items():
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    python = repository / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    git(repository, "add", "-A")
    git(repository, "commit", "-qm", "base")
    return repository


def run_tests(repository: Path, *, process: bool = False) -> dict | None:
    report = reports.path_for("s1")
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest_arguments = ["-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
    if process:
        subprocess.run([sys.executable, "-m", "pytest", *pytest_arguments], cwd=repository, capture_output=True, check=False)
    else:
        run_pytest(pytest_arguments, repository)
    return hook("post-bash", command(repository, "pytest -q"))


def subagent_breaks_calc(project: Path) -> None:
    edit(project / "calc.py", CALC, BROKEN_CALC, agent="a1")
    run_tests(project)


def released_rules(plugin_data: Path) -> list[str]:
    log = plugin_data / "released.jsonl"
    if not log.exists():
        return []
    return [json.loads(line)["rule"] for line in log.read_text(encoding="utf-8").splitlines()]


def test_a_subagent_is_blocked_once_then_leaves_without_a_hard_block(project: Path):
    subagent_breaks_calc(project)
    answers = [stop(agent="a1", reply=FAILURE_REPLY) for _ in range(2)]
    assert answers[0]["decision"] == "block"
    assert NEW_FAILURE in answers[0]["reason"]
    assert (answers[1] or {}).get("decision") != "block"


def test_the_main_stop_still_blocks_on_a_failure_a_subagent_left(project: Path, plugin_data: Path):
    subagent_breaks_calc(project)
    for _ in range(2):
        stop(agent="a1", reply=FAILURE_REPLY)
    main = stop()
    assert main["decision"] == "block"
    assert NEW_FAILURE in main["reason"]
    assert NEW_FAILURE not in released_rules(plugin_data)


def test_a_main_failure_owed_for_four_stops_stays_open_and_is_never_released(project: Path, plugin_data: Path):
    edit(project / "calc.py", CALC, BROKEN_CALC)
    run_tests(project)
    answers = [stop() for _ in range(4)]
    assert [answer.get("decision") for answer in answers[:3]] == ["block"] * 3
    assert all(NEW_FAILURE in answer["reason"] for answer in answers[:3])
    assert answers[3] == {"systemMessage": stop_policy.left_open(1)}
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert not any(NEW_FAILURE in key or "test_add" in key for key in session["released"])
    assert NEW_FAILURE not in released_rules(plugin_data)
    assert f"{STILL_OPEN}\n- tests/test_calc.py: {NEW_FAILURE}" in trace.block(project)


def test_a_main_stop_with_a_hard_and_a_soft_violation_releases_only_the_soft_one(project: Path, plugin_data: Path):
    edit(project / "calc.py", CALC, COMMENTED_BROKEN_CALC)
    run_tests(project)
    answers = [stop(reply=CALC_REPLY) for _ in range(2)]
    assert [answer["decision"] for answer in answers] == ["block"] * 2
    second = answers[1]["reason"]
    assert second.startswith("quality-gates blocked this stop:\n")
    assert f"These never pass: {NEW_FAILURE}." in second
    assert second.endswith(f"1 other violation(s) were let through and logged in {plugin_data / 'released.jsonl'}.")
    assert released_rules(plugin_data) == ["no-comments"]


@pytest.mark.e2e
def test_a_main_stop_with_a_hard_and_a_soft_violation_releases_only_the_soft_one_through_the_process(project: Path, plugin_data: Path):
    edit(project / "calc.py", CALC, COMMENTED_BROKEN_CALC)
    run_tests(project, process=True)
    answers = [stop(reply=CALC_REPLY) for _ in range(2)]
    assert [answer["decision"] for answer in answers] == ["block"] * 2
    second = answers[1]["reason"]
    assert second.startswith("quality-gates blocked this stop:\n")
    assert f"These never pass: {NEW_FAILURE}." in second
    assert second.endswith(f"1 other violation(s) were let through and logged in {plugin_data / 'released.jsonl'}.")
    assert released_rules(plugin_data) == ["no-comments"]
    block = trace.block(project)
    assert f"{LET_THROUGH}\n- calc.py: no-comments" in block
    assert f"{STILL_OPEN}\n- tests/test_calc.py: {NEW_FAILURE}" in block
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert session["base"]


def test_a_released_violation_the_session_then_fixes_leaves_the_record_and_the_trace(repository: Path, plugin_data: Path):
    two_stops(repository)
    edit(repository / "src" / "m.py", COMMENTED, CLEAN)
    assert stop() is None
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert session["released"] == []
    assert trace.block(repository) == ""


def test_a_released_violation_still_present_stays_released_and_traced(repository: Path, plugin_data: Path):
    two_stops(repository)
    assert stop(reply=REPLY) is None
    session = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert [key.split("\x1f")[1] for key in session["released"]] == ["no-comments"]
    assert "- src/m.py: no-comments — the client asked for it" in trace.block(repository)
