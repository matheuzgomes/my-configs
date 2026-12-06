import json
import time
from pathlib import Path

from quality_gates import running
from tests.support import hook

CLEAN = "def total(values):\n    return sum(values)\n"
COMMENTED = "def total(values):\n    # add them up\n    return sum(values)\n"


def edit(path: Path, before: str | None, after: str, agent: str | None = None) -> dict | None:
    path.write_text(after, encoding="utf-8")
    payload = {
        "session_id": "s1",
        "tool_name": "Write",
        "tool_input": {"file_path": str(path), "content": after},
        "tool_response": {"filePath": str(path), "originalFile": before},
    }
    if agent:
        payload["agent_id"] = agent
    return hook("post-edit", payload)


def stop(agent: str | None = None, reply: str = "") -> dict | None:
    payload = {"session_id": "s1", "transcript_path": "", "last_assistant_message": reply}
    if agent:
        payload["agent_id"] = agent
    return hook("stop", payload)


def session_file(plugin_data: Path) -> Path:
    return plugin_data / "sessions" / "s1.json"


def read_session(plugin_data: Path) -> dict:
    return json.loads(session_file(plugin_data).read_text(encoding="utf-8"))


def main_violation(repository: Path) -> None:
    edit(repository / "src" / "b.py", CLEAN, COMMENTED)


def test_a_working_subagent_lets_the_main_chat_stop_pass_unjudged(repository: Path, plugin_data: Path):
    edit(repository / "src" / "a.py", CLEAN, COMMENTED, agent="a1")
    assert stop() is None
    assert "main" not in read_session(plugin_data)["stops"]


def test_the_main_chat_stop_passes_while_a_blocked_subagent_is_still_working(repository: Path):
    path = repository / "src" / "a.py"
    edit(path, CLEAN, COMMENTED, agent="a1")
    assert stop(agent="a1")["decision"] == "block"
    assert stop() is None


def test_an_allowed_subagent_stop_releases_the_main_chat(repository: Path, plugin_data: Path):
    path = repository / "src" / "a.py"
    edit(path, CLEAN, COMMENTED, agent="a1")
    assert stop(agent="a1")["decision"] == "block"
    edit(path, COMMENTED, CLEAN, agent="a1")
    assert stop(agent="a1") is None
    assert "a1" not in read_session(plugin_data)["working"]
    main_violation(repository)
    assert stop()["decision"] == "block"


def test_a_started_subagent_holds_the_main_chat_before_its_first_edit(repository: Path):
    main_violation(repository)
    hook("subagent-start", {"session_id": "s1", "agent_id": "a2"})
    assert stop() is None


def test_a_stale_working_subagent_does_not_hold_the_main_chat(repository: Path, plugin_data: Path):
    main_violation(repository)
    record = read_session(plugin_data)
    record["working"] = {"a1": time.time() - 2 * running.STALE_SECONDS}
    session_file(plugin_data).write_text(json.dumps(record), encoding="utf-8")
    assert stop()["decision"] == "block"
