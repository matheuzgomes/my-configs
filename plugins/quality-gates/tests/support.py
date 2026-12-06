import json
import os
import subprocess
import sys
from pathlib import Path

import hook as hook_script
from quality_gates import environment

PLUGIN = Path(__file__).parents[1]


def hook(mode: str, payload: dict) -> dict | None:
    cwd: str = str(payload.get("cwd") or os.getcwd())
    with environment.use(dict(os.environ), cwd):
        text: str = hook_script.respond(mode, json.dumps(payload))
    return json.loads(text) if text.strip() else None


def hook_process(mode: str, payload: dict) -> dict | None:
    done = subprocess.run(
        [sys.executable, "-P", "-c", "import hook; hook.main()", mode],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        env=os.environ | {"PYTHONPATH": str(PLUGIN)},
    )
    return json.loads(done.stdout) if done.stdout else None
