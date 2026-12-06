"""The C client of the hooks, compiled into the plugin's data folder and rebuilt only when its source changes."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from quality_gates import environment, tools

CLIENT = "qg-client"
DIGEST = "qg-client.sha"
COMPILE_TIMEOUT = 10
CHECK = "qg-client"


def ensure_client(data: Path, source: Path) -> Path | None:
    """The compiled client in `data` for the current `source`, compiled when missing or stale; None when there is no source or it cannot be built, the latter noted as skipped."""
    if not source.exists():
        return None
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if (data / CLIENT).exists() and _recorded(data) == digest:
        return data / CLIENT
    return _compile(data, source, digest)


def _recorded(data: Path) -> str:
    recorded = data / DIGEST
    return recorded.read_bytes().decode().strip() if recorded.exists() else ""


def _compile(data: Path, source: Path, digest: str) -> Path | None:
    cc: str | None = shutil.which("cc")
    bounded: float | None = tools.limit(COMPILE_TIMEOUT)
    if cc is None or bounded is None:
        tools.skip(CHECK)
        return None
    data.mkdir(parents=True, exist_ok=True)
    temp = data / f"{CLIENT}.{os.getpid()}.tmp"
    done: subprocess.CompletedProcess[bytes] | None
    try:
        done = subprocess.run(
            [cc, "-O2", "-o", str(temp), str(source)],
            capture_output=True,
            timeout=bounded,
            env=environment.snapshot(),
        )
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode != 0:
        temp.unlink(missing_ok=True)
        tools.skip(CHECK)
        return None
    os.replace(temp, data / CLIENT)
    (data / DIGEST).write_bytes(digest.encode())
    return data / CLIENT
