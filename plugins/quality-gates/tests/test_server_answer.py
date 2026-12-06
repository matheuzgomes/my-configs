import socket
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest

from quality_gates import environment, server
from tests.test_server import section


class Chunked:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def recv(self, count: int) -> bytes:
        size = min(count, 4)
        chunk, self.data = self.data[:size], self.data[size:]
        return chunk


@pytest.fixture
def pair() -> Iterator[tuple[socket.socket, socket.socket]]:
    left, right = socket.socketpair()
    yield left, right
    left.close()
    right.close()


def read_all(connection: socket.socket) -> bytes:
    received = bytearray()
    while chunk := connection.recv(4096):
        received += chunk
    return bytes(received)


def test_the_hook_answers_inside_the_working_directory_of_the_event(
    pair: tuple[socket.socket, socket.socket], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, served = pair
    monkeypatch.setattr(server.hook, "respond", lambda event, payload: str(environment.cwd({})))
    client.sendall(section(b"UserPromptSubmit") + section(str(tmp_path).encode()) + section(b"") + section(b"{}"))
    server._answer(served)
    served.close()
    body = str(tmp_path).encode()
    assert read_all(client) == b"\0" + len(body).to_bytes(4, "big") + body


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A=1\0", {"A": "1"}),
        ("A=b=c\0", {"A": "b=c"}),
    ],
)
def test_environment_splits_each_entry_at_its_first_equals_sign(text: str, expected: dict[str, str]) -> None:
    assert server._environment(text) == expected


def test_a_request_keeps_an_undecodable_environment_byte_as_a_surrogate(
    pair: tuple[socket.socket, socket.socket],
) -> None:
    client, served = pair
    client.sendall(section(b"UserPromptSubmit") + section(b"") + section(b"A=\xff") + section(b"{}"))
    event, cwd, env, payload = server._request(served)
    assert (event, cwd, env, payload) == ("UserPromptSubmit", "", {"A": "\udcff"}, "{}")


@pytest.mark.parametrize(
    ("length", "message"),
    [
        pytest.param(server.MAX_SECTION + 1, "section longer than the limit", id="a_section_longer_than_the_limit_names_the_limit"),
        pytest.param(server.MAX_SECTION, "connection closed inside a section", id="a_section_of_exactly_the_limit_is_read_not_refused"),
    ],
)
def test_a_section_length_is_checked_against_the_limit(pair: tuple[socket.socket, socket.socket], length: int, message: str) -> None:
    client, served = pair
    client.sendall(length.to_bytes(server.LENGTH_BYTES, "big"))
    client.close()
    with pytest.raises(ValueError) as caught:
        server._section(served)
    assert str(caught.value) == message


def test_a_closed_connection_inside_a_read_names_the_section(pair: tuple[socket.socket, socket.socket]) -> None:
    client, served = pair
    client.close()
    with pytest.raises(ValueError) as caught:
        server._read_exact(served, 4)
    assert str(caught.value) == "connection closed inside a section"


def test_read_exact_asks_only_for_the_bytes_still_missing() -> None:
    connection = cast(socket.socket, Chunked(b"abcdefghijkl"))
    assert server._read_exact(connection, 10) == b"abcdefghij"
