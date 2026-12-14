"""Temp paths and disposable build outputs the guards let through."""

import pytest
from guardlib import paths


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("/tmp/x/y", True, id="temp-root-file"),
        pytest.param("/var/tmp/a", True, id="var-temp"),
        pytest.param("/home/u/s/scratchpad/out", True, id="scratchpad"),
        pytest.param("/tmp/mktemp/q", True, id="mktemp"),
        pytest.param("/tmp", False, id="temp-root-itself"),
        pytest.param("/home/u/repo/src", False, id="repository"),
        pytest.param("src", False, id="relative-in-repository"),
    ],
)
def test_temp_paths(path: str, *, expected: bool) -> None:
    assert paths.is_temp(path) is expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("node_modules", True, id="node-modules"),
        pytest.param("a/__pycache__/b", True, id="pycache-in-path"),
        pytest.param(".venv-3.12", True, id="venv-prefix"),
        pytest.param("pkg.egg-info", True, id="egg-info"),
        pytest.param(".metrics/mutate", True, id="metrics"),
        pytest.param("src/app", False, id="source"),
    ],
)
def test_disposable_paths(path: str, *, expected: bool) -> None:
    assert paths.is_disposable(path) is expected
