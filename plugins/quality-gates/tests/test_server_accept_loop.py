import socket
import threading
from collections.abc import Iterator
from pathlib import Path

import hook as hook_script
import pytest
from test_server import make_root, request_bytes, section

from quality_gates import server

IDLE = 0.5
CLIENT_WAIT = 5
PROMPT = '{"prompt": "hello"}'
EXPECTED = b"\0" + section(hook_script.respond("user-prompt", PROMPT).encode())


@pytest.fixture
def loop(tmp_path: Path) -> Iterator[tuple[Path, threading.Thread]]:
    path = tmp_path / "qg.sock"
    listener = server._bind(path)
    assert listener is not None
    root = make_root(tmp_path)
    thread = threading.Thread(target=server._accept_loop, args=(listener, root, server.signature(root), IDLE), daemon=True)
    thread.start()
    yield path, thread
    thread.join(timeout=CLIENT_WAIT)
    listener.close()


def ask(path: Path) -> bytes:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(CLIENT_WAIT)
    with client:
        client.connect(str(path))
        client.sendall(request_bytes("user-prompt", PROMPT))
        client.shutdown(socket.SHUT_WR)
        reply = bytearray()
        while chunk := client.recv(65536):
            reply += chunk
    return bytes(reply)


@pytest.mark.parametrize("connections", [1, 2])
def test_each_connection_gets_the_answer_in_turn(loop: tuple[Path, threading.Thread], connections: int) -> None:
    path, _ = loop
    replies = [ask(path) for _ in range(connections)]
    assert replies == [EXPECTED] * connections
