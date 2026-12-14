import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from test_server import make_root, section

import hook as hook_script
from quality_gates import client_build, environment, hooks, runtime, server

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN / "client" / "qg-client.c"
HOOK = PLUGIN / "bin" / "hook"
SERVE_IDLE = 0.5
PAYLOAD = json.dumps({"prompt": "hello"})
SLOW = [sys.executable, "-c", "import sys; sys.stdout.write('SLOW')"]
ECHO = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read()); sys.exit(3)"]
SHIM = '#!/bin/sh\necho "$@"\n'
HOOK_COMMAND = re.compile(r'sh "\$\{CLAUDE_PLUGIN_ROOT\}/bin/hook" \S+')


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Path:
    built = client_build.ensure_client(tmp_path_factory.mktemp("client"), SOURCE)
    assert built is not None
    return built


@contextmanager
def running(root: Path, data: Path) -> Iterator[Path]:
    thread = threading.Thread(target=server.serve, args=(data, root, SERVE_IDLE))
    thread.start()
    socket_path = data / server.SOCKET
    deadline = time.monotonic() + 5
    while not socket_path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        yield socket_path
    finally:
        thread.join(timeout=5)
        assert not thread.is_alive()


def answer_once(listener: socket.socket, reply: bytes | None) -> None:
    connection, _ = listener.accept()
    with connection:
        if reply is not None:
            while connection.recv(65536) != b"":
                continue
            connection.sendall(reply)


@contextmanager
def fake_server(socket_path: Path, reply: bytes | None) -> Iterator[Path]:
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.settimeout(5)
    listener.bind(str(socket_path))
    listener.listen()
    thread = threading.Thread(target=answer_once, args=(listener, reply))
    thread.start()
    try:
        yield socket_path
    finally:
        thread.join(timeout=5)
        listener.close()
        assert not thread.is_alive()


def run_client(client: Path, socket_path: Path, fallback: list[str], event: str, stdin: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(client), str(socket_path), event, "--", *fallback],
        input=stdin.encode(),
        capture_output=True,
        check=False,
    )


def fake_run(*args: object, **kwargs: object) -> dict[str, str]:
    return {"systemMessage": f"{environment.get('X')}|{environment.cwd({})}"}


def write_shim(folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / name
    script.write_text(SHIM, encoding="utf-8")
    script.chmod(0o755)


def hook_env(bin_dir: Path, data: Path | None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "CLAUDE_PLUGIN_DATA"}
    env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    if data is not None:
        env["CLAUDE_PLUGIN_DATA"] = str(data)
    return env


def run_hook(env: dict[str, str]) -> str:
    done = subprocess.run(["sh", str(HOOK), "user-prompt"], env=env, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def load_hooks() -> dict[str, list[dict[str, Any]]]:
    return json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]


def test_a_served_user_prompt_prints_what_respond_returns(client: Path, tmp_path: Path) -> None:
    with running(PLUGIN, tmp_path / "data") as socket_path:
        done = run_client(client, socket_path, SLOW, "user-prompt", PAYLOAD)
    assert done.returncode == 0
    assert done.stdout == hook_script.respond("user-prompt", PAYLOAD).encode()


def test_a_peer_that_closes_at_once_leaves_the_client_alive_for_the_fallback(client: Path, tmp_path: Path) -> None:
    with fake_server(tmp_path / "fake.sock", None) as socket_path:
        done = run_client(client, socket_path, SLOW, "user-prompt", "x" * (2 * 1024 * 1024))
    assert done.returncode == 0
    assert done.stdout == b"SLOW"


@pytest.mark.parametrize(
    ("reply", "stdout"),
    [
        pytest.param(b"\0" + (100).to_bytes(4, "big") + b"short", b"SLOW", id="cut-short"),
        pytest.param(b"\0" + section(b'{"ok": 1}'), b'{"ok": 1}', id="complete"),
    ],
)
def test_a_reply_is_printed_only_when_its_length_matches(client: Path, tmp_path: Path, reply: bytes, stdout: bytes) -> None:
    with fake_server(tmp_path / "fake.sock", reply) as socket_path:
        done = run_client(client, socket_path, SLOW, "user-prompt", PAYLOAD)
    assert done.returncode == 0
    assert done.stdout == stdout


def test_without_a_socket_the_fallback_prints_the_payload_and_its_exit_code(client: Path, tmp_path: Path) -> None:
    done = run_client(client, tmp_path / "missing.sock", ECHO, "user-prompt", PAYLOAD)
    assert done.stdout == PAYLOAD.encode()
    assert done.returncode == 3


def test_a_server_that_closes_without_a_status_byte_leaves_the_output_to_the_fallback(client: Path, tmp_path: Path) -> None:
    root = make_root(tmp_path)
    with running(root, tmp_path / "data") as socket_path:
        (root / "quality_gates" / "a.py").write_text("A = 12345\n", encoding="utf-8")
        done = run_client(client, socket_path, ECHO, "user-prompt", PAYLOAD)
    assert done.stdout == PAYLOAD.encode()


def test_a_change_made_as_the_socket_appears_still_closes_the_server(client: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_root(tmp_path)
    bind = server._bind

    def bind_then_change(path: Path) -> socket.socket | None:
        listener = bind(path)
        (root / "quality_gates" / "a.py").write_text("A = 12345\n", encoding="utf-8")
        return listener

    monkeypatch.setattr(server, "_bind", bind_then_change)
    with running(root, tmp_path / "data") as socket_path:
        done = run_client(client, socket_path, ECHO, "user-prompt", PAYLOAD)
    assert done.stdout == PAYLOAD.encode()


def test_the_reply_carries_the_environment_and_working_directory_of_the_event(client: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("X", "a")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(hooks, "run", fake_run)
    with running(PLUGIN, tmp_path / "data") as socket_path:
        done = run_client(client, socket_path, SLOW, "stop", "{}")
    assert f"a|{tmp_path}".encode() in done.stdout


def test_fewer_than_four_arguments_exit_with_status_two(client: Path) -> None:
    done = subprocess.run([str(client), "sock", "stop"], input=b"", capture_output=True, check=False)
    assert done.returncode == 2


def test_without_plugin_data_bin_hook_runs_the_hook_through_uv(tmp_path: Path) -> None:
    write_shim(tmp_path / "bin", "uv")
    output = run_hook(hook_env(tmp_path / "bin", None))
    assert output == f"run -q --no-project --python >=3.14 {PLUGIN}/hook.py user-prompt"


@pytest.mark.parametrize("through_link", [False, True])
def test_with_plugin_data_bin_hook_hands_the_event_to_the_client_of_the_resolved_root(tmp_path: Path, *, through_link: bool) -> None:
    data = tmp_path / "data"
    root = PLUGIN
    if through_link:
        root = tmp_path / "link"
        root.symlink_to(PLUGIN)
    write_shim(runtime.folder(data, PLUGIN), "qg-client")
    env = hook_env(tmp_path / "bin", data)
    env["CLAUDE_PLUGIN_ROOT"] = str(root)
    output = run_hook(env)
    assert output == f"{runtime.folder(data, PLUGIN)}/qg.sock user-prompt -- uv run -q --no-project --python >=3.14 {PLUGIN}/hook.py user-prompt"


def test_bin_hook_ignores_a_client_at_the_flat_data_folder(tmp_path: Path) -> None:
    data = tmp_path / "data"
    write_shim(tmp_path / "bin", "uv")
    write_shim(data, "qg-client")
    output = run_hook(hook_env(tmp_path / "bin", data))
    assert output == f"run -q --no-project --python >=3.14 {PLUGIN}/hook.py user-prompt"


def test_every_hook_command_calls_bin_hook_with_its_event() -> None:
    commands = [entry["command"] for groups in load_hooks().values() for group in groups for entry in group["hooks"]]
    assert commands
    assert [command for command in commands if not HOOK_COMMAND.fullmatch(command)] == []


def test_the_post_edit_hook_runs_only_for_python_files_of_each_tool() -> None:
    groups = [group for group in load_hooks()["PostToolUse"] if group["hooks"][0]["command"].endswith("post-edit")]
    assert [(group["matcher"], group["hooks"][0]["if"]) for group in groups] == [
        ("Write", "Write(//**/*.py)"),
        ("Edit", "Edit(//**/*.py)"),
        ("MultiEdit", "MultiEdit(//**/*.py)"),
    ]
