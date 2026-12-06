import subprocess
from pathlib import Path

import pytest

from quality_gates import stop_policy


def add_origin(root: Path, url: str) -> None:
    subprocess.run(["git", "-C", str(root), "remote", "add", "origin", url], check=True)


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://github.com/org/repo.git", "repo"),
        ("https://github.com/org/repo", "repo"),
        ("git@github.com:org/repo.git", "repo"),
        ("/srv/git/repo.git", "repo"),
        pytest.param(None, "", id="a_repository_without_origin_has_no_remote_name"),
    ],
)
def test_remote_name_is_the_last_path_segment_without_git_suffix(repository: Path, url: str | None, name: str) -> None:
    if url is not None:
        add_origin(repository, url)
    assert stop_policy._remote(repository) == name


def test_a_failed_git_command_has_no_remote_name_even_with_output(repository: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def failed(args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, stdout="https://github.com/org/repo.git\n", stderr="")

    monkeypatch.setattr(stop_policy.subprocess, "run", failed)
    assert stop_policy._remote(repository) == ""
