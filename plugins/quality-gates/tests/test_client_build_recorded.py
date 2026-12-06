import hashlib
import os
from pathlib import Path

import pytest

from quality_gates import client_build, tools

VALID = "int main(void){return 0;}\n"


def write_source(folder: Path, text: str) -> Path:
    source = folder / "qg-client.c"
    source.write_text(text, encoding="utf-8")
    return source


def digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_missing_digest_file_reads_as_an_empty_digest(tmp_path: Path) -> None:
    assert client_build._recorded(tmp_path) == ""


def test_a_recorded_digest_is_read_without_surrounding_whitespace(tmp_path: Path) -> None:
    (tmp_path / "qg-client.sha").write_text(" abc123\n", encoding="utf-8")
    assert client_build._recorded(tmp_path) == "abc123"


def test_compile_creates_a_missing_nested_data_folder(tmp_path: Path) -> None:
    source = write_source(tmp_path, VALID)
    data = tmp_path / "a" / "b"
    assert client_build._compile(data, source, digest_of(source)) == data / "qg-client"
    assert (data / "qg-client.sha").read_text(encoding="utf-8") == digest_of(source)


def test_the_compiler_runs_quiet_bounded_and_with_the_snapshot_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    marker = tmp_path / "compiler.txt"
    shim = tmp_path / "cc"
    shim.write_text(f'#!/bin/sh\nprintf "%s|%s|%s" "$QG_TEST" "$1 $2" "$4" > "{marker}"\ncp "$4" "$3"\n', encoding="utf-8")
    shim.chmod(0o755)
    monkeypatch.setattr(client_build.shutil, "which", lambda name: str(shim))
    monkeypatch.setattr(client_build.environment, "snapshot", lambda: {"PATH": os.environ["PATH"], "QG_TEST": "1"})
    source = write_source(tmp_path, VALID)
    assert client_build._compile(tmp_path / "data", source, digest_of(source)) == tmp_path / "data" / "qg-client"
    assert marker.read_text(encoding="utf-8") == f"1|-O2 -o|{source}"


def test_the_compilers_output_never_reaches_the_hook_stdout_or_stderr(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    shim = tmp_path / "cc"
    shim.write_text('#!/bin/sh\necho out-noise\necho err-noise >&2\ncp "$4" "$3"\n', encoding="utf-8")
    shim.chmod(0o755)
    monkeypatch.setattr(client_build.shutil, "which", lambda name: str(shim))
    source = write_source(tmp_path, VALID)
    assert client_build._compile(tmp_path / "data", source, digest_of(source)) == tmp_path / "data" / "qg-client"
    captured = capfd.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_a_compile_past_its_time_limit_is_noted_as_skipped_and_leaves_no_temp_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools.clear_skipped()
    monkeypatch.setattr(client_build.tools, "limit", lambda timeout: 0.0)
    source = write_source(tmp_path, VALID)
    data = tmp_path / "data"
    assert client_build._compile(data, source, digest_of(source)) is None
    assert "qg-client" in tools.skipped()
    assert list(data.glob("*.tmp")) == []
