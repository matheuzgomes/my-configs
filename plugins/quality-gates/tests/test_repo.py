import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from quality_gates import environment, moves, repo, stop_policy
from quality_gates.violation import Violation

CALLS: list[tuple[ModuleType, Callable[[], object]]] = [
    (repo, lambda: repo.python_files(Path("/x"))),
    (repo, lambda: repo.head_text(Path("/x/a.py"))),
    (moves, lambda: moves.with_origins([(Path("/x/a.py"), "", "value = 1\n")])),
    (stop_policy, lambda: stop_policy.release([(Violation("/x/a.py", 1, "tests-green", "m", "a"), "why")], "s")),
]


@pytest.fixture(autouse=True)
def data_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize(("module", "call"), CALLS, ids=["python_files", "head_text", "with_origins", "release"])
def test_git_runs_with_the_event_environment(monkeypatch: pytest.MonkeyPatch, module: ModuleType, call: Callable[[], object]) -> None:
    seen: dict[str, object] = {}

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    with environment.use({"K": "v"}, "/"):
        call()
    assert seen["env"] == {"K": "v"}


READ_TEXT = (
    "import sys\n"
    "from pathlib import Path\n"
    "from quality_gates import repo\n"
    "sys.stdout.buffer.write(repr(repo.text(Path(sys.argv[1]))).encode())\n"
)


def test_a_file_is_read_as_utf8_whatever_the_locale(tmp_path: Path) -> None:
    path = tmp_path / "u.txt"
    path.write_bytes("café naïve\n".encode())
    result = subprocess.run(
        [sys.executable, "-X", "utf8=0", "-c", READ_TEXT, str(path)],
        env={"LC_ALL": "C", "LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONPATH": str(Path(repo.__file__).parents[1])},
        capture_output=True,
        check=True,
    )
    assert result.stdout.decode() == "'café naïve\\n'"
