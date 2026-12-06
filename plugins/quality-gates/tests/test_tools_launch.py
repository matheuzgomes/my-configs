import subprocess
import sys
from pathlib import Path

import pytest

from quality_gates import environment, tools

PYTHON: str = sys.executable
F401_ONLY = '[lint]\nselect = ["F401"]\n'


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param("print('hello')", "hello\n", id="test_launch_decodes_the_output_as_text"),
        pytest.param("import sys; sys.stdout.buffer.write(b'ok\\xff')", "ok�", id="test_launch_replaces_undecodable_output_bytes"),
    ],
)
def test_launch_decodes_the_output_as_text(tmp_path: Path, code: str, expected: str) -> None:
    done = tools._launch([PYTHON, "-c", code], tmp_path, None, 30)
    assert done is not None
    assert done.stdout == expected


def test_launch_gives_up_at_the_timeout(tmp_path: Path) -> None:
    assert tools._launch([PYTHON, "-c", "import time; time.sleep(5)"], tmp_path, None, 0.5) is None


def test_launch_runs_with_the_snapshot_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(environment, "snapshot", lambda: {"QG_LAUNCH_MARK": "seen"})
    done = tools._launch([PYTHON, "-c", "import os; print(os.environ.get('QG_LAUNCH_MARK', 'absent'))"], tmp_path, None, 30)
    assert done is not None
    assert done.stdout == "seen\n"


def test_run_direct_launch_gives_up_at_the_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_direct", lambda arguments: [PYTHON, "-c", "import time; time.sleep(5)"])
    assert tools._run(["qg-probe@1", "-c", "print(1)"], tmp_path, timeout=1) is None


def test_run_uvx_launch_runs_in_the_given_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_direct", lambda arguments: None)
    monkeypatch.setattr(tools, "_uvx", lambda: PYTHON)
    done = tools._run(["-c", "import os; print(os.getcwd())"], tmp_path)
    assert done is not None
    assert done.stdout == f"{tmp_path.resolve()}\n"


def test_run_uvx_launch_gives_up_at_the_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_direct", lambda arguments: None)
    monkeypatch.setattr(tools, "_uvx", lambda: PYTHON)
    assert tools._run(["-c", "import time; time.sleep(5)"], tmp_path, timeout=1) is None


def test_run_falls_back_to_uvx_when_the_direct_binary_cannot_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "_direct", lambda arguments: [str(tmp_path / "missing-binary")])
    monkeypatch.setattr(tools, "_uvx", lambda: PYTHON)
    done = tools._run(["-c", "print('uvx ran')"], tmp_path)
    assert done is not None
    assert done.stdout == "uvx ran\n"


@pytest.mark.parametrize("text", ["import os\n", "import os  # noqa\n"], ids=["plain", "marked-noqa"])
def test_ruff_reports_the_findings_of_the_text_even_on_lines_marked_noqa(tmp_path: Path, text: str) -> None:
    config = tmp_path / "ruff.toml"
    config.write_text(F401_ONLY, encoding="utf-8")
    findings = tools.ruff(tmp_path / "module.py", text, config)
    assert findings is not None
    assert [finding["code"] for finding in findings] == ["F401"]


def test_ruff_reports_findings_without_applying_the_fixes(tmp_path: Path) -> None:
    config = tmp_path / "ruff.toml"
    config.write_text("fix = true\n" + F401_ONLY, encoding="utf-8")
    findings = tools.ruff(tmp_path / "module.py", "import os\n", config)
    assert findings is not None
    assert [finding["code"] for finding in findings] == ["F401"]


def test_ruff_skips_a_path_excluded_relative_to_the_config_folder(tmp_path: Path) -> None:
    config = tmp_path / "ruff.toml"
    config.write_text('exclude = ["skip.py"]\n' + F401_ONLY, encoding="utf-8")
    assert tools.ruff(Path("skip.py"), "import os\n", config) == []


def test_ruff_names_a_relative_path_after_the_config_folder(tmp_path: Path) -> None:
    config = tmp_path / "ruff.toml"
    config.write_text(F401_ONLY, encoding="utf-8")
    findings = tools.ruff(Path("module.py"), "import os\n", config)
    assert findings is not None
    assert [finding["filename"] for finding in findings] == [str((tmp_path / "module.py").resolve())]


def test_ruff_reads_an_empty_output_as_no_findings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "ruff.toml"
    config.write_text(F401_ONLY, encoding="utf-8")
    silent = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    monkeypatch.setattr(tools, "_run", lambda arguments, cwd, stdin=None: silent)
    assert tools.ruff(tmp_path / "module.py", "import os\n", config) == []
