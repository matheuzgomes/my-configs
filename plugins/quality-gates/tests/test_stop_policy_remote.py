import subprocess
from pathlib import Path

import pytest

from quality_gates import stop_policy


def add_origin(repository: Path, url: str) -> None:
    subprocess.run(["git", "-C", str(repository), "remote", "add", "origin", url], check=True)


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://example.com/acme/widget.git", "widget"),
        ("https://example.com/acme/widget", "widget"),
        ("git@example.com:acme/gadget.git", "gadget"),
        pytest.param(None, "", id="remote_name_is_empty_when_the_repository_has_no_origin"),
    ],
)
def test_remote_name_is_the_last_path_segment_without_git_suffix(repository: Path, url: str | None, name: str) -> None:
    if url is not None:
        add_origin(repository, url)

    assert stop_policy._remote(repository) == name
