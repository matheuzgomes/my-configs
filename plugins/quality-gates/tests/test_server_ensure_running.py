import contextlib
import os
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from quality_gates import environment, runtime, server
from test_server import PLUGIN

REAL_POPEN = subprocess.Popen

STAND_IN = """import os
fds = [os.readlink(f"/proc/self/fd/{fd}") for fd in (0, 1, 2)]
with open(os.environ["QG_OUT"], "w", encoding="utf-8") as out:
    out.write("|".join([os.getcwd(), str(os.getsid(0) == os.getpid()), *fds]))
"""


def plant_stand_in(root: Path) -> None:
    (root / "quality_gates").mkdir(parents=True)
    (root / "quality_gates" / "__init__.py").write_text("", encoding="utf-8")
    (root / "quality_gates" / "server.py").write_text(STAND_IN, encoding="utf-8")


def read_when_written(path: Path, wait: float = 5.0) -> str:
    deadline = time.monotonic() + wait
    while not (path.exists() and path.read_text(encoding="utf-8")) and time.monotonic() < deadline:
        time.sleep(0.01)
    return path.read_text(encoding="utf-8") if path.exists() else ""


@contextlib.contextmanager
def stdin_is_a_pipe() -> Iterator[None]:
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    try:
        yield
    finally:
        os.dup2(saved, 0)
        for fd in (read_end, write_end, saved):
            os.close(fd)


def test_a_listener_with_a_full_backlog_counts_as_down_after_the_connect_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data = tmp_path / "data"
    socket_path = runtime.folder(data, tmp_path) / server.SOCKET
    socket_path.parent.mkdir(parents=True)
    marker = tmp_path / "spawned"
    monkeypatch.setattr(server.subprocess, "Popen", lambda *args, **kwargs: marker.touch())
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(socket_path))
        listener.listen(0)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as filler:
            filler.connect(str(socket_path))
            worker = threading.Thread(target=server.ensure_running, args=(data, tmp_path), daemon=True)
            worker.start()
            worker.join(timeout=5)
            assert not worker.is_alive()
            assert marker.exists()


@pytest.mark.parametrize("place", ["flat", "other-root"])
def test_a_server_of_another_root_does_not_count_as_running(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, place: str) -> None:
    data = tmp_path / "data"
    root = tmp_path / "root"
    folder = data if place == "flat" else runtime.folder(data, tmp_path / "other")
    socket_path = folder / server.SOCKET
    socket_path.parent.mkdir(parents=True)
    marker = tmp_path / "spawned"
    monkeypatch.setattr(server, "_spawn", lambda spawned_root: marker.touch())
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(socket_path))
        listener.listen(0)
        server.ensure_running(data, root)
    assert marker.exists()


def test_spawn_runs_the_server_module_from_root_with_null_streams(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "root"
    plant_stand_in(root)
    out = tmp_path / "out.txt"
    monkeypatch.setattr(environment, "snapshot", lambda: dict(os.environ, QG_OUT=str(out)))
    monkeypatch.setattr(server.subprocess, "Popen", lambda *args, **kwargs: REAL_POPEN(*args, **kwargs).wait())
    with stdin_is_a_pipe():
        server._spawn(root)
        written = read_when_written(out)
    assert written == f"{root.resolve()}|True|/dev/null|/dev/null|/dev/null"


def test_ensure_running_starts_the_server_from_the_root_it_is_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "root"
    plant_stand_in(root)
    out = tmp_path / "out.txt"
    monkeypatch.setattr(environment, "snapshot", lambda: dict(os.environ, QG_OUT=str(out)))
    monkeypatch.setattr(server.subprocess, "Popen", lambda *args, **kwargs: REAL_POPEN(*args, **kwargs).wait())
    monkeypatch.chdir(tmp_path)
    server.ensure_running(tmp_path / "data", root)
    assert read_when_written(out).split("|")[0] == str(root.resolve())


def test_main_serves_the_plugin_data_folder_from_the_plugin_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, plugin_data: Path
) -> None:
    marker = tmp_path / "served"
    monkeypatch.setattr(server, "serve", lambda data, root: marker.write_text(f"{data}|{root}", encoding="utf-8"))
    server.main()
    assert marker.read_text(encoding="utf-8") == f"{runtime.folder(plugin_data, PLUGIN)}|{PLUGIN}"
