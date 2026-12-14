from pathlib import Path

import pytest

from quality_gates import hooks, stop_policy, suite, trace
from quality_gates.stop_policy import Verdict


@pytest.mark.parametrize("payload", [{}, {"tool_input": {}}, {"tool_input": {"file_path": ""}}])
def test_pre_edit_without_a_file_path_is_allowed(payload: dict) -> None:
    assert hooks.pre_edit(payload) is None


@pytest.mark.parametrize("payload", [{}, {"tool_input": {}}, {"tool_response": {}, "tool_input": {}}])
def test_post_edit_without_a_file_path_is_not_judged(payload: dict) -> None:
    assert hooks.post_edit(payload) is None


@pytest.mark.parametrize("tool_input", [{}, {"subagent_type": None}, {"subagent_type": 7}])
def test_pre_agent_without_a_string_subagent_type_is_allowed(tool_input: dict) -> None:
    assert hooks.pre_agent({"tool_input": tool_input}) is None


def test_release_without_a_let_through_violation_returns_none() -> None:
    decision = stop_policy.Decision(verdict=Verdict.CLEAN, record={})
    assert hooks._release(decision, [], {}, {"session_id": "s1"}) is None


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(None, id="test_command_directory_without_a_command_is_the_working_folder"),
        pytest.param("pytest -q", id="test_command_directory_of_a_command_without_cd_is_the_working_folder"),
        pytest.param("echo 'cd elsewhere'", id="test_command_directory_of_a_quoted_cd_is_the_working_folder"),
    ],
)
def test_command_directory_without_a_cd_is_the_working_folder(tmp_path: Path, command: str | None) -> None:
    assert trace.command_directory(command, tmp_path) == tmp_path


@pytest.mark.parametrize(
    ("command", "folder"),
    [
        pytest.param("cd 'top dir'/plugins/pkg && make test", "top dir/plugins/pkg", id="single-quoted-head-then-bare-tail"),
        pytest.param('cd "top"\'s\'/pkg; pytest', "tops/pkg", id="double-then-single-quoted-parts"),
        pytest.param("cd plain/pkg && pytest", "plain/pkg", id="bare-word"),
        pytest.param("bash -c 'cd plain/pkg && pytest -q'", "plain/pkg", id="inside-bash-c"),
        pytest.param('sh -lc "cd plain/pkg; pytest"', "plain/pkg", id="inside-sh-lc"),
    ],
)
def test_command_directory_reads_the_whole_cd_word(tmp_path: Path, command: str, folder: str) -> None:
    assert trace.command_directory(command, tmp_path) == tmp_path / folder


def test_run_key_without_a_cwd_or_a_command_is_empty() -> None:
    assert suite._run_key({"tool_input": {}}) == ""


def test_run_key_with_a_cwd_inside_the_repository_is_its_root(repository: Path) -> None:
    assert suite._run_key({"cwd": str(repository / "src"), "tool_input": {}}) == str(repository)
