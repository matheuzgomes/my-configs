import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from quality_gates import client_build, tools

VALID = "int main(void){return 0;}\n"
BROKEN = "int main(void){\n"


@pytest.fixture(autouse=True)
def fresh_skips() -> None:
    tools.clear_skipped()


def write_source(folder: Path, text: str) -> Path:
    source = folder / "qg-client.c"
    source.write_text(text, encoding="utf-8")
    return source


def digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_missing_source_returns_none_without_a_skip(tmp_path: Path) -> None:
    assert client_build.ensure_client(tmp_path / "data", tmp_path / "missing.c") is None
    assert tools.skipped() == set()


def test_a_valid_source_builds_an_executable_and_records_its_digest(tmp_path: Path) -> None:
    source = write_source(tmp_path, VALID)
    data = tmp_path / "data"
    built = client_build.ensure_client(data, source)
    assert built == data / "qg-client"
    assert os.access(built, os.X_OK)
    assert subprocess.run([str(built)], check=False).returncode == 0
    assert (data / "qg-client.sha").read_text(encoding="utf-8") == digest_of(source)


def test_an_unchanged_source_reuses_the_build_without_compiling(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = write_source(tmp_path, VALID)
    data = tmp_path / "data"
    client_build.ensure_client(data, source)

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("the client was compiled again")

    monkeypatch.setattr(client_build.subprocess, "run", fail)
    assert client_build.ensure_client(data, source) == data / "qg-client"


def test_a_changed_source_is_compiled_again(tmp_path: Path) -> None:
    source = write_source(tmp_path, VALID)
    data = tmp_path / "data"
    client_build.ensure_client(data, source)
    changed = write_source(tmp_path, "int main(void){ return 0; }\n")
    assert client_build.ensure_client(data, changed) == data / "qg-client"
    assert (data / "qg-client.sha").read_text(encoding="utf-8") == digest_of(changed)


def test_a_missing_cc_is_noted_as_skipped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = write_source(tmp_path, VALID)
    monkeypatch.setattr(client_build.shutil, "which", lambda name: None)
    assert client_build.ensure_client(tmp_path / "data", source) is None
    assert "qg-client" in tools.skipped()


def test_a_source_that_does_not_compile_is_noted_and_leaves_no_temp_file(tmp_path: Path) -> None:
    source = write_source(tmp_path, BROKEN)
    data = tmp_path / "data"
    assert client_build.ensure_client(data, source) is None
    assert "qg-client" in tools.skipped()
    assert list(data.glob("*.tmp")) == []
