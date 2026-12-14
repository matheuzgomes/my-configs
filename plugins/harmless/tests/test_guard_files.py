"""Tests for the file-tool guard: secret paths, secret writes and HARMLESS_GUARDS switches."""

import pytest
from guardlib.files import decide_files
from guardlib.rules import Answer

READ_TEMPLATE = "{path} is a secret file. Read .env.example for the variable names, or ask the user for the value."
WRITE_TEMPLATE = "{path} is a secret file. The user creates and edits it: tell them which variable to add."
GUARD_REASON = "This changes HARMLESS_GUARDS, which turns the guards off. Needs the user's approval."
GITHUB_TOKEN = "ghp_" + "a" * 36
SLACK_TOKEN = "xoxb-" + "1" * 12 + "-" + "2" * 12 + "-" + "a" * 24


def _call(tool: str, data: dict[str, object]) -> dict[str, object]:
    """A PreToolUse payload for one tool call."""
    return {"tool_name": tool, "tool_input": data}


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(".env", id="dotenv"),
        pytest.param("/r/.env.local", id="dotenv-local"),
        pytest.param("~/.aws/credentials", id="aws-credentials"),
        pytest.param("id_rsa", id="ssh-private-key"),
    ],
)
def test_read_denies_secret_paths(path: str) -> None:
    result = decide_files(_call("Read", {"file_path": path}))
    assert result == Answer("deny", READ_TEMPLATE.format(path=path))


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(".env.example", id="dotenv-example"),
        pytest.param("src/a.py", id="source"),
        pytest.param("id_rsa.pub", id="ssh-public-key"),
    ],
)
def test_read_allows_ordinary_paths(path: str) -> None:
    assert decide_files(_call("Read", {"file_path": path})) is None


@pytest.mark.parametrize(
    ("tool", "data"),
    [
        pytest.param("Write", {"file_path": ".env", "content": "A=1"}, id="write"),
        pytest.param("Edit", {"file_path": ".env", "old_string": "a", "new_string": "b"}, id="edit"),
        pytest.param(
            "MultiEdit",
            {"file_path": ".env", "edits": [{"old_string": "a", "new_string": "b"}]},
            id="multi-edit",
        ),
    ],
)
def test_writes_deny_secret_paths(tool: str, data: dict[str, object]) -> None:
    result = decide_files(_call(tool, data))
    assert result == Answer("deny", WRITE_TEMPLATE.format(path=".env"))


def test_notebook_edit_allows_clean_source() -> None:
    data: dict[str, object] = {"notebook_path": "x.ipynb", "new_source": "print(1)"}
    assert decide_files(_call("NotebookEdit", data)) is None


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"path": ".env"}, id="path"),
        pytest.param({"path": "src", "glob": "*.env*"}, id="glob"),
        pytest.param({"path": "src", "type": "env"}, id="type"),
    ],
)
def test_grep_denies_secret_search(data: dict[str, object]) -> None:
    result = decide_files(_call("Grep", data))
    assert result is not None
    assert result.decision == "deny"


def test_grep_allows_ordinary_search() -> None:
    assert decide_files(_call("Grep", {"path": "src", "glob": "*.py"})) is None


def test_glob_is_never_denied() -> None:
    assert decide_files(_call("Glob", {"pattern": "**/.env"})) is None


@pytest.mark.parametrize(
    ("tool", "data", "token"),
    [
        pytest.param("Write", {"file_path": "src/a.py", "content": GITHUB_TOKEN}, GITHUB_TOKEN, id="write"),
        pytest.param(
            "Edit",
            {"file_path": "src/a.py", "old_string": "x", "new_string": SLACK_TOKEN},
            SLACK_TOKEN,
            id="edit",
        ),
        pytest.param(
            "MultiEdit",
            {
                "file_path": "src/a.py",
                "edits": [
                    {"old_string": "x", "new_string": "y"},
                    {"old_string": "y", "new_string": SLACK_TOKEN},
                ],
            },
            SLACK_TOKEN,
            id="multi-edit-second",
        ),
    ],
)
def test_secret_in_written_text_is_denied_without_echoing_it(
    tool: str, data: dict[str, object], token: str
) -> None:
    result = decide_files(_call(tool, data))
    assert result is not None
    assert result.decision == "deny"
    assert "src/a.py" in result.reason
    assert token not in result.reason


def test_github_token_reason_names_the_rule() -> None:
    result = decide_files(_call("Write", {"file_path": "src/a.py", "content": GITHUB_TOKEN}))
    assert result is not None
    assert "github-token" in result.reason


def test_settings_write_with_guard_switch_asks() -> None:
    data: dict[str, object] = {"file_path": "/r/.claude/settings.json", "content": '{"HARMLESS_GUARDS": "off"}'}
    assert decide_files(_call("Write", data)) == Answer("ask", GUARD_REASON)


def test_settings_write_without_guard_switch_passes() -> None:
    data: dict[str, object] = {"file_path": "/r/.claude/settings.json", "content": '{"OTHER": "off"}'}
    assert decide_files(_call("Write", data)) is None


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(_call("Bash", {"command": "cat .env"}), id="bash-tool"),
        pytest.param({"tool_name": "Read"}, id="missing-tool-input"),
        pytest.param({"tool_input": {"file_path": ".env"}}, id="missing-tool-name"),
        pytest.param(_call("Write", {"content": "A=1"}), id="missing-path"),
        pytest.param(_call("Write", {"file_path": "src/a.py", "content": 3}), id="non-text-content"),
    ],
)
def test_unrelated_or_incomplete_payloads_pass(payload: dict[str, object]) -> None:
    assert decide_files(payload) is None
