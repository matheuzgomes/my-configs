"""The productdoc hook denies every productdoc run that does not go through scripts/productdoc.sh."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = ["python3", str(PLUGIN / "hooks" / "productdoc-local.py")]
HOOKS_JSON = PLUGIN / "hooks" / "hooks.json"
WRAPPER = PLUGIN / "scripts" / "productdoc.sh"
ALLOW = "allow"
DENY = "deny"


def output(payload: dict[str, Any], env: dict[str, str] | None = None) -> str:
    """The hook's stdout for the payload."""
    done = subprocess.run(HOOK, input=json.dumps(payload), capture_output=True, text=True, check=True, env=env)
    return done.stdout


def decision(payload: dict[str, Any]) -> str:
    """The hook's permission decision for the payload: `allow` when it prints nothing."""
    stdout = output(payload)
    return json.loads(stdout)["hookSpecificOutput"]["permissionDecision"] if stdout else ALLOW


def bash(command: str) -> dict[str, Any]:
    """A PreToolUse payload of a Bash call running `command`."""
    return {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/repo"}


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("npx product-doc serve .scratch/productdoc/x", id="npx"),
        pytest.param("npx --yes product-doc@0.22.0 share .scratch/productdoc/x", id="npx-pinned-share"),
        pytest.param("DO_NOT_TRACK=1 npx product-doc@latest guide", id="npx-with-assignment"),
        pytest.param("product-doc share .scratch/productdoc/x", id="global-binary"),
        pytest.param("/usr/local/bin/product-doc login", id="binary-by-path"),
        pytest.param("cd /repo && npx product-doc serve .", id="after-cd"),
        pytest.param("npm exec product-doc -- serve .", id="npm-exec"),
        pytest.param("npm x product-doc serve .", id="npm-x"),
        pytest.param("pnpm dlx product-doc serve .", id="pnpm-dlx"),
        pytest.param("yarn dlx product-doc serve .", id="yarn-dlx"),
        pytest.param("bunx product-doc serve .", id="bunx"),
        pytest.param("pnpx product-doc serve .", id="pnpx"),
        pytest.param("npx --package=product-doc product-doc serve .", id="package-flag"),
        pytest.param("npx @tanishqkancharla/diffmap .diffmap/specs/x", id="legacy-package"),
        pytest.param("diffmap .diffmap/specs/x", id="legacy-binary"),
        pytest.param("bash -c 'npx product-doc share x'", id="inside-bash-c"),
        pytest.param("env DO_NOT_TRACK=1 npx product-doc serve .", id="env-wrapper"),
        pytest.param("node_modules/.bin/product-doc validate x", id="local-bin"),
        pytest.param("pnpm --filter a exec product-doc share x", id="manager-flag-before-verb"),
        pytest.param("npm --prefix . exec product-doc share", id="manager-option-value-before-verb"),
        pytest.param("yarn product-doc share x", id="yarn-bin"),
        pytest.param("bun run product-doc share x", id="bun-run"),
        pytest.param("npx -c 'product-doc share x'", id="npx-call-string"),
        pytest.param("node node_modules/product-doc/bin.js share x", id="node-on-the-package"),
        pytest.param("deno run npm:product-doc share x", id="deno-npm-specifier"),
        pytest.param("node node_modules/.bin/product-doc share x", id="node-on-the-bin-shim"),
        pytest.param("node ./node_modules/.bin/diffmap x", id="node-on-the-legacy-bin-shim"),
        pytest.param("corepack pnpm dlx product-doc serve .", id="corepack"),
        pytest.param("volta run npx product-doc serve .", id="volta"),
    ],
)
def test_a_productdoc_run_outside_the_wrapper_is_denied(command: str) -> None:
    assert decision(bash(command)) == DENY


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(f"{WRAPPER} serve .scratch/productdoc/x --root /repo", id="wrapper-serve"),
        pytest.param(f"bash {WRAPPER} validate .scratch/productdoc/x", id="wrapper-through-bash"),
        pytest.param("npm view product-doc version", id="npm-view"),
        pytest.param("npm install product-doc@0.22.0", id="npm-install"),
        pytest.param("pnpm add -D product-doc", id="pnpm-add"),
        pytest.param("npm update product-doc", id="npm-update"),
        pytest.param("pnpm up product-doc", id="pnpm-up"),
        pytest.param("node scripts/build.js", id="node-other-script"),
        pytest.param("node scripts/build.js docs/product-doc/", id="node-over-a-directory-of-that-name"),
        pytest.param("npx prettier --check docs/product-doc/", id="npx-over-a-directory-of-that-name"),
        pytest.param("npm run lint -- product-doc/", id="npm-run-over-a-directory-of-that-name"),
        pytest.param("grep -rn product-doc README.md", id="grep"),
        pytest.param("echo npx product-doc serve", id="echo"),
        pytest.param('git commit -m "run npx product-doc later"', id="quoted-in-commit"),
        pytest.param("npx prettier --check .", id="other-package"),
        pytest.param("git status", id="git-status"),
    ],
)
def test_other_commands_pass(command: str) -> None:
    assert decision(bash(command)) == ALLOW


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"tool_name": "Read", "tool_input": {"file_path": "product-doc"}}, id="other-tool"),
        pytest.param({"tool_name": "Bash", "tool_input": {}}, id="no-command"),
    ],
)
def test_a_payload_without_a_bash_command_passes(payload: dict[str, Any]) -> None:
    assert decision(payload) == ALLOW


def test_the_denial_names_the_wrapper_by_its_absolute_path() -> None:
    reason = json.loads(output(bash("npx product-doc serve .")))["hookSpecificOutput"]["permissionDecisionReason"]
    assert str(WRAPPER) in reason


def test_guards_off_lets_the_run_through() -> None:
    env = {"PATH": "/usr/bin:/bin", "HARMLESS_GUARDS": "off"}
    assert output(bash("npx product-doc share x"), env) == ""


def test_the_hook_runs_on_every_bash_call() -> None:
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    commands = [hook["command"] for entry in hooks if entry["matcher"] == "Bash" for hook in entry["hooks"]]
    assert any("productdoc-local.py" in command for command in commands)
