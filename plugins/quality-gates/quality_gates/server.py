"""A resident server that answers hook events on a Unix socket, so a served event skips the interpreter start-up.

Each connection carries four sections (event, cwd, environment, payload), each a 4-byte big-endian length and
its bytes. The reply is a status byte 0 and the hook's answer. The server stops when no connection arrives for
IDLE_SECONDS, when a plugin file changes under it, or when another server already holds the lock.
"""

import fcntl
import hook
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

from quality_gates import environment, runtime, state

SOCKET = "qg.sock"
LOCK = "qg-server.lock"
IDLE_SECONDS = 1800
MAX_SECTION = 16 * 1024 * 1024
CONNECT_TIMEOUT = 0.2
READ_TIMEOUT = 10
BACKLOG = 64
LENGTH_BYTES = 4
REPLY_MARK = b"\0"
type Signature = tuple[tuple[str, int, int], ...]


def signature(root: Path) -> Signature:
    """The relative name, modification time and size of each file the server answers with, sorted."""
    paths: list[Path] = [root / "hook.py", *(root / "quality_gates").glob("*.py")]
    return tuple(sorted(_stamp(root, path) for path in paths))


def _stamp(root: Path, path: Path) -> tuple[str, int, int]:
    name = path.relative_to(root).as_posix()
    try:
        info: os.stat_result = path.stat()
    except FileNotFoundError:
        return name, -1, -1
    return name, info.st_mtime_ns, info.st_size


def serve(data: Path, root: Path, idle_seconds: float = IDLE_SECONDS) -> None:
    """Answer hook events on the socket in data, the folder the socket and lock go in, until the server is idle, superseded or changed."""
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (data / LOCK).open("wb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        recorded: Signature = signature(root)
        listener: socket.socket | None = _bind(data / SOCKET)
        if listener is None:
            return
        try:
            _accept_loop(listener, root, recorded, idle_seconds)
        finally:
            listener.close()
            (data / SOCKET).unlink(missing_ok=True)


def _bind(path: Path) -> socket.socket | None:
    """A listening socket at path, or None when the socket cannot be bound."""
    path.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX)
    try:
        listener.bind(str(path))
        path.chmod(0o600)
        listener.listen(BACKLOG)
    except OSError:
        listener.close()
        return None
    return listener


def _accept_loop(listener: socket.socket, root: Path, recorded: Signature, idle_seconds: float) -> None:
    """Serve each connection on its own thread until the listener is idle or the plugin files changed from their recorded signature."""
    listener.settimeout(idle_seconds)
    threads: list[threading.Thread] = []
    try:
        while True:
            connection: socket.socket
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                return
            if signature(root) != recorded:
                connection.close()
                return
            threads = [running for running in threads if running.is_alive()]
            thread = threading.Thread(target=_answer, args=(connection,))
            thread.start()
            threads.append(thread)
    finally:
        for thread in threads:
            thread.join()


def _answer(connection: socket.socket) -> None:
    """Answer one request inside the event's environment and working directory, then close the connection."""
    with connection:
        try:
            connection.settimeout(READ_TIMEOUT)
            event, cwd, env, payload = _request(connection)
            with environment.use(env, cwd):
                text: str = hook.respond(event, payload)
            body: bytes = text.encode()
            connection.sendall(REPLY_MARK + len(body).to_bytes(LENGTH_BYTES) + body)
        except (OSError, TimeoutError, ValueError):
            return


def _request(connection: socket.socket) -> tuple[str, str, dict[str, str], str]:
    event = _section(connection).decode()
    cwd = _section(connection).decode()
    environ = _section(connection).decode(errors="surrogateescape")
    payload = _section(connection).decode()
    return event, cwd, _environment(environ), payload


def _environment(text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for entry in text.split("\0"):
        if entry:
            name, value = entry.split("=", 1)
            env[name] = value
    return env


def _section(connection: socket.socket) -> bytes:
    size = int.from_bytes(_read_exact(connection, LENGTH_BYTES))
    if size > MAX_SECTION:
        raise ValueError("section longer than the limit")
    return _read_exact(connection, size)


def _read_exact(connection: socket.socket, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        chunk = connection.recv(count - len(data))
        if not chunk:
            raise ValueError("connection closed inside a section")
        data += chunk
    return bytes(data)


def ensure_running(data: Path, root: Path) -> None:
    """Start the server from root unless a server already accepts connections on the socket in data."""
    try:
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(CONNECT_TIMEOUT)
            probe.connect(str(runtime.folder(data, root) / SOCKET))
    except OSError:
        _spawn(root)


def _spawn(root: Path) -> None:
    try:
        subprocess.Popen(
            [sys.executable, "-m", "quality_gates.server"],
            cwd=root,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment.snapshot(),
        )
    except OSError:
        return


def main() -> None:
    """Serve the hook events of the plugin this module belongs to, from the plugin data folder."""
    root: Path = Path(__file__).resolve().parent.parent
    serve(runtime.folder(state.data_folder(), root), root)


if __name__ == "__main__":
    main()
