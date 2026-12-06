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


@pytest.fixture
def git_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "scratch").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "scratch" / "probe.py").write_text("x = 1\n", encoding="utf-8")
    (root / "src" / "m.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


@pytest.mark.parametrize(("name", "expected"), [("scratch/probe.py", True), ("src/m.py", False)])
def test_git_ignores_only_the_files_its_rules_match(git_root: Path, name: str, *, expected: bool) -> None:
    assert repo.ignored(git_root / name) is expected


def test_a_file_outside_every_repository_is_not_ignored(git_root: Path) -> None:
    assert repo.ignored(git_root.parent / "loose.py") is False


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
