import contextlib
import fcntl
import io
import json
import runpy
import socket
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

import pytest

import hook as hook_script
from quality_gates import environment, hooks, runtime, server, state

PLUGIN = Path(__file__).resolve().parents[1]
SERVE_IDLE = 5


def section(text: bytes) -> bytes:
    return len(text).to_bytes(4, "big") + text


def request_bytes(event: str, payload: str, environ: str = "") -> bytes:
    return b"".join(section(part) for part in (event.encode(), b"", environ.encode(), payload.encode()))


def connected(path: Path, wait: float = 5.0) -> socket.socket:
    """A client socket connected to path, retried while the server has bound but not yet listens."""
    deadline = time.monotonic() + wait
    while True:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(5)
        try:
            client.connect(str(path))
        except ConnectionRefusedError:
            client.close()
            if time.monotonic() > deadline:
                raise
            time.sleep(0.01)
        else:
            return client


def ask(path: Path, raw: bytes) -> bytes:
    with connected(path) as client:
        reply = bytearray()
        try:
            client.sendall(raw)
            client.shutdown(socket.SHUT_WR)
            while chunk := client.recv(65536):
                reply += chunk
        except (BrokenPipeError, ConnectionResetError):
            return b""
    return bytes(reply)


def make_root(base: Path) -> Path:
    root = base / "root"
    (root / "quality_gates").mkdir(parents=True)
    (root / "hook.py").write_text("", encoding="utf-8")
    (root / "quality_gates" / "a.py").write_text("A = 1\n", encoding="utf-8")
    return root


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[Path, threading.Thread]]:
    data = tmp_path / "data"
    root = make_root(tmp_path)
    thread = threading.Thread(target=server.serve, args=(data, root, SERVE_IDLE), daemon=True)
    thread.start()
    socket_path = data / server.SOCKET
    deadline = time.monotonic() + 5
    while not socket_path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    yield socket_path, thread
    if thread.is_alive():
        (root / "quality_gates" / "stop.py").write_text("STOP = 1\n", encoding="utf-8")
        with contextlib.suppress(ConnectionError, FileNotFoundError):
            ask(socket_path, request_bytes("stop", "{}"))
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_a_served_user_prompt_replies_with_what_respond_returns(served: tuple[Path, threading.Thread]) -> None:
    socket_path, _ = served
    payload = json.dumps({"prompt": "hello"})
    reply = ask(socket_path, request_bytes("user-prompt", payload))
    assert reply == b"\0" + section(hook_script.respond("user-prompt", payload).encode())


def test_a_changed_plugin_file_stops_the_server_without_a_reply(served: tuple[Path, threading.Thread], tmp_path: Path) -> None:
    socket_path, thread = served
    (tmp_path / "root" / "quality_gates" / "a.py").write_text("A = 12345\n", encoding="utf-8")
    reply = ask(socket_path, request_bytes("stop", "{}"))
    thread.join(timeout=5)
    assert reply == b""
    assert not thread.is_alive()
    assert not socket_path.exists()


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param((server.MAX_SECTION + 1).to_bytes(4, "big"), id="oversized"),
        pytest.param((10).to_bytes(4, "big") + b"abc", id="short-read"),
        pytest.param(section(b"\xff") + section(b"") + section(b"") + section(b"{}"), id="event-not-utf-8"),
        pytest.param(request_bytes("stop", "{}", environ="NO_EQUALS"), id="environment-without-equals"),
    ],
)
def test_a_malformed_request_gets_no_reply(served: tuple[Path, threading.Thread], raw: bytes) -> None:
    socket_path, _ = served
    assert ask(socket_path, raw) == b""


def test_concurrent_connections_each_see_their_own_environment(monkeypatch: pytest.MonkeyPatch, served: tuple[Path, threading.Thread]) -> None:
    socket_path, _ = served
    barrier = threading.Barrier(2, timeout=5)

    def run(event: str, payload: dict[str, object]) -> dict[str, str | None] | None:
        barrier.wait()
        return {"systemMessage": environment.get("X")}

    monkeypatch.setattr(hooks, "run", run)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda value: ask(socket_path, request_bytes("stop", "{}", environ=f"X={value}")), ["a", "b"]))
    assert [json.loads(reply[5:])["systemMessage"] for reply in replies] == ["a", "b"]


def test_a_silent_connection_times_out_and_the_server_exits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(server, "READ_TIMEOUT", 0.2)
    data = tmp_path / "data"
    thread = threading.Thread(target=server.serve, args=(data, make_root(tmp_path), 0.5), daemon=True)
    thread.start()
    socket_path = data / server.SOCKET
    deadline = time.monotonic() + 5
    while not socket_path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as silent:
        silent.settimeout(5)
        silent.connect(str(socket_path))
        thread.join(timeout=2)
        returned = not thread.is_alive()
    thread.join(timeout=1)
    assert returned
    assert not socket_path.exists()


def test_a_stamp_of_a_missing_file_has_no_time_or_size(tmp_path: Path) -> None:
    assert server._stamp(tmp_path, tmp_path / "missing.py") == ("missing.py", -1, -1)


def test_an_idle_server_returns_and_removes_its_socket(tmp_path: Path) -> None:
    data = tmp_path / "data"
    thread = threading.Thread(target=server.serve, args=(data, make_root(tmp_path), 0.2), daemon=True)
    thread.start()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert not (data / server.SOCKET).exists()


def test_a_held_lock_makes_serve_return_at_once(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    started = time.monotonic()
    with (data / server.LOCK).open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        server.serve(data, make_root(tmp_path), idle_seconds=2)
    assert time.monotonic() - started < 5
    assert not (data / server.SOCKET).exists()


def test_a_socket_path_that_is_too_long_makes_serve_return(tmp_path: Path) -> None:
    data = tmp_path / ("d" * 120)
    started = time.monotonic()
    server.serve(data, make_root(tmp_path), idle_seconds=2)
    assert time.monotonic() - started < 5
    assert not (data / server.SOCKET).exists()


def test_running_the_module_serves_the_plugin_data_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data = tmp_path / "data"
    folder = runtime.folder(data, Path(server.__file__).resolve().parent.parent)
    folder.mkdir(parents=True)
    monkeypatch.setattr(state, "data_folder", lambda: data)
    with (folder / server.LOCK).open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        runpy.run_module("quality_gates.server", run_name="__main__")
    assert not (folder / server.SOCKET).exists()


@pytest.mark.parametrize(
    ("switch", "spawned"),
    [pytest.param(None, True, id="default"), pytest.param("off", False, id="switched-off")],
)
def test_main_answers_then_asks_for_a_server_unless_switched_off(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    switch: str | None,
    *,
    spawned: bool,
) -> None:
    marker = tmp_path / "spawned"
    monkeypatch.setattr(hook_script, "newer_python", lambda: None)
    monkeypatch.setattr(sys, "argv", ["hook.py", "user-prompt"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    monkeypatch.setattr(server, "ensure_running", lambda data, root: marker.touch())
    if switch is None:
        monkeypatch.delenv(hook_script.SERVER_SWITCH, raising=False)
    else:
        monkeypatch.setenv(hook_script.SERVER_SWITCH, switch)
    hook_script.main()
    assert capsys.readouterr().out == hook_script.respond("user-prompt", "{}")
    assert marker.exists() == spawned


@pytest.mark.parametrize("listening", [pytest.param(False, id="no-socket"), pytest.param(True, id="listener")])
def test_ensure_running_spawns_the_server_only_without_a_listener(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, listening: bool
) -> None:
    data = tmp_path / "data"
    folder = runtime.folder(data, tmp_path)
    folder.mkdir(parents=True)
    marker = tmp_path / "spawned"

    def popen(*args: object, **kwargs: object) -> None:
        marker.touch()

    monkeypatch.setattr(server.subprocess, "Popen", popen)
    with ExitStack() as stack:
        if listening:
            listener = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
            listener.bind(str(folder / server.SOCKET))
            listener.listen()
        server.ensure_running(data, tmp_path)
    assert marker.exists() == (not listening)


def test_ensure_running_ignores_a_server_that_cannot_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    marker = tmp_path / "attempted"

    def popen(*args: object, **kwargs: object) -> None:
        marker.touch()
        raise OSError("no interpreter")

    monkeypatch.setattr(server.subprocess, "Popen", popen)
    assert server.ensure_running(tmp_path / "data", tmp_path) is None
    assert marker.exists()


def test_a_crash_answers_with_a_system_message_and_logs_the_traceback(monkeypatch: pytest.MonkeyPatch, plugin_data: Path) -> None:
    def boom(event: str, payload: dict[str, object]) -> dict[str, object] | None:
        raise RuntimeError("boom")

    monkeypatch.setattr(hooks, "run", boom)
    answer = json.loads(hook_script.respond("stop", "{}"))
    assert "RuntimeError: boom" in answer["systemMessage"]
    log = (plugin_data / "errors.log").read_text(encoding="utf-8")
    assert "Traceback" in log
    assert "RuntimeError: boom" in log


def test_a_client_waits_for_a_socket_that_is_bound_before_it_listens(tmp_path: Path) -> None:
    path = tmp_path / "late.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        threading.Timer(0.2, listener.listen).start()
        with connected(path) as client:
            assert client.getpeername() == str(path)


def test_a_client_gives_up_on_a_socket_that_never_listens(tmp_path: Path) -> None:
    path = tmp_path / "dead.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        with pytest.raises(ConnectionRefusedError):
            connected(path, wait=0.05)
