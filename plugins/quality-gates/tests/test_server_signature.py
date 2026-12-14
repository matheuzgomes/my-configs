import socket
import stat
import threading
from pathlib import Path

import hook as hook_script
import pytest
from test_server import make_root, request_bytes, section

from quality_gates import server

IDLE = 0.3
CLIENT_WAIT = 5
PAYLOAD = '{"prompt": "hello"}'


def bound_listener(folder: Path) -> tuple[socket.socket, Path]:
    path = folder / "qg.sock"
    listener = server._bind(path)
    assert listener is not None
    return listener, path


def connect(path: Path) -> socket.socket:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(CLIENT_WAIT)
    client.connect(str(path))
    return client


def test_the_loop_returns_when_idle_and_does_not_block_forever(tmp_path: Path) -> None:
    listener, _ = bound_listener(tmp_path)
    root = make_root(tmp_path)
    worker = threading.Thread(target=server._accept_loop, args=(listener, root, server.signature(root), 0.2), daemon=True)
    worker.start()
    worker.join(timeout=CLIENT_WAIT)
    listener.close()
    assert not worker.is_alive()


def test_each_connection_is_answered_on_a_thread_the_loop_joins(tmp_path: Path) -> None:
    listener, path = bound_listener(tmp_path)
    client = connect(path)
    client.sendall(request_bytes("user-prompt", PAYLOAD))
    client.shutdown(socket.SHUT_WR)
    root = make_root(tmp_path)
    server._accept_loop(listener, root, server.signature(root), IDLE)
    listener.close()
    reply = client.recv(65536)
    client.close()
    assert reply == b"\0" + section(hook_script.respond("user-prompt", PAYLOAD).encode())


def test_a_plugin_file_changed_while_serving_closes_the_connection_unanswered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = make_root(tmp_path)
    real_signature = server.signature
    calls: list[Path] = []

    def changing_signature(folder: Path) -> server.Signature:
        result = real_signature(folder)
        if not calls:
            (folder / "quality_gates" / "a.py").write_text("A = 22\n", encoding="utf-8")
        calls.append(folder)
        return result

    monkeypatch.setattr(server, "signature", changing_signature)
    listener, path = bound_listener(tmp_path)
    client = connect(path)
    server._accept_loop(listener, root, server.signature(root), IDLE)
    listener.close()
    reply = client.recv(1)
    client.close()
    assert reply == b""


def test_the_socket_is_listening_and_readable_only_by_its_owner(tmp_path: Path) -> None:
    listener, path = bound_listener(tmp_path)
    try:
        assert listener.family == socket.AF_UNIX
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        listener.close()


def test_the_plugin_signature_names_the_hook_and_each_plugin_module(tmp_path: Path) -> None:
    names = [name for name, _, _ in server.signature(make_root(tmp_path))]
    assert names == ["hook.py", "quality_gates/a.py"]


def test_serve_hands_the_root_and_the_idle_limit_to_the_loop(tmp_path: Path) -> None:
    data = tmp_path / "data"
    server.serve(data, make_root(tmp_path), idle_seconds=IDLE)
    assert not (data / server.SOCKET).exists()


def test_serve_creates_a_nested_data_folder_readable_only_by_its_owner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(server, "_accept_loop", lambda *args: None)
    data = tmp_path / "missing" / "plugin-data"
    server.serve(data, make_root(tmp_path))
    assert stat.S_IMODE(data.stat().st_mode) == 0o700


def test_serve_returns_quietly_when_the_socket_is_already_gone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data = tmp_path / "data"

    def remove_socket(*args: object) -> None:
        (data / server.SOCKET).unlink()

    monkeypatch.setattr(server, "_accept_loop", remove_socket)
    server.serve(data, make_root(tmp_path))
    assert not (data / server.SOCKET).exists()
