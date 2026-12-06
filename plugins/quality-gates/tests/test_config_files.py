import json
import tempfile
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import given, strategies as st
from hypothesis import settings as hypothesis_settings

from quality_gates import config_files
from quality_gates.config_files import Kind

WATCHED = ["ruff.toml", "pyproject.toml", "setup.cfg", ".coveragerc", ".pre-commit-config.yaml", "pyrightconfig.json"]
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=8),
    lambda children: st.lists(children, max_size=3) | st.dictionaries(st.text(max_size=8), children, max_size=3),
    max_leaves=20,
)


def nested(depth: int) -> str:
    return "[" * depth + "]" * depth


@pytest.mark.parametrize("name", WATCHED)
@hypothesis_settings(max_examples=300)
@given(text=st.text())
def test_any_text_returns_a_dict_or_none_and_raises_nothing(name: str, text: str):
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(config_files.environment, "get", return_value=None):
        result = config_files.settings(config_files.kind(Path(folder) / name), Path(folder) / name, text)
    assert result is None or isinstance(result, dict)


@pytest.mark.parametrize(
    ("name", "text"),
    [
        pytest.param("ruff.toml", "x = " + nested(1000), id="toml array 1000 deep in ruff.toml"),
        pytest.param("pyproject.toml", "x = " + nested(1000), id="toml array 1000 deep in pyproject.toml"),
        pytest.param(".pre-commit-config.yaml", nested(1000), id="yaml array 1000 deep"),
        pytest.param(".pre-commit-config.yaml", nested(100000), id="yaml array 100000 deep"),
        pytest.param("pyrightconfig.json", nested(100000), id="json array 100000 deep"),
        pytest.param("pyrightconfig.json", nested(100), id="json array 100 deep, parsed on any stack"),
    ],
)
def test_arrays_nested_too_deep_to_parse_return_none(name: str, text: str):
    assert config_files.settings(config_files.kind(Path("/p") / name), Path("/p") / name, text) is None


@hypothesis_settings(max_examples=200)
@given(value=JSON_VALUES)
def test_any_json_value_as_pyright_config_returns_a_dict_or_none(value: object):
    path = Path("/p") / "pyrightconfig.json"
    result = config_files.settings(Kind.JSON, path, json.dumps(value))
    assert result is None or isinstance(result, dict)


def test_a_value_nested_within_the_depth_limit_keeps_its_settings():
    text = '{"exclude": ' + nested(10) + "}"
    assert config_files.settings(config_files.kind(Path("/p/pyrightconfig.json")), Path("/p/pyrightconfig.json"), text) == {"tool.pyright.exclude": json.loads(nested(10))}
