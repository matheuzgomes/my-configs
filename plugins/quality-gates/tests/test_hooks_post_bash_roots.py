from pathlib import Path

import pytest

from quality_gates import hooks, state
from tests.support import hook
from tests.test_hooks_tool_events import CLEAN, MODULE, SESSION, VIOLATING, shell_payload, write


def test_shell_change_is_recorded_under_the_repository_root_of_its_agent(repository: Path) -> None:
    hook("pre-bash", shell_payload(repository, agent="a1"))
    write(repository, MODULE, VIOLATING)
    hook("post-bash", shell_payload(repository, agent="a1"))
    with state.session(SESSION) as record:
        assert record.edited_in == {str(repository): {"a1": record.edited["a1"]}}


def test_shell_change_inside_a_project_folder_is_recorded_under_that_project(repository: Path) -> None:
    write(repository, "pkg/pyproject.toml", "[project]\nname = 'pkg'\n")
    hook("pre-bash", shell_payload(repository, agent="a1"))
    write(repository, "pkg/mod.py", VIOLATING)
    hook("post-bash", shell_payload(repository, agent="a1"))
    with state.session(SESSION) as record:
        assert record.edited_in == {str(repository / "pkg"): {"a1": record.edited["a1"]}}


def _without_cwd(repository: Path, tool_use: str) -> dict:
    payload = shell_payload(repository)
    del payload["cwd"]
    payload["tool_use_id"] = tool_use
    return payload


def test_a_shell_command_without_a_cwd_does_not_watch_the_folder_the_process_runs_in(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repository)
    hook("pre-bash", _without_cwd(repository, "toolu_1"))
    assert hook("post-bash", _without_cwd(repository, "toolu_1")) is None
    write(repository, MODULE, VIOLATING)
    hook("pre-bash", _without_cwd(repository, "toolu_2"))
    assert hook("post-bash", _without_cwd(repository, "toolu_2")) is None


def test_coverage_groups_the_changes_by_their_project(repository: Path) -> None:
    write(repository, "pkg/pyproject.toml", "[project]\nname = 'pkg'\n")
    change = (repository / "pkg" / "mod.py", "", CLEAN)
    assert hooks._by_project([change]) == {repository / "pkg": [change]}
