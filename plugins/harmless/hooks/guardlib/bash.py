"""Decide whether one Bash tool call is allowed, asked about or denied."""

from typing import cast

from guardlib.answer import Payload
from guardlib.damage import lost
from guardlib.fallback import fallback
from guardlib.rules import Answer, Finding, judge
from guardlib.secrets import staged
from guardlib.shell import TooDeep, commands

TOO_DEEP = "Nested more than 5 levels deep; the guard cannot check it. Needs the user's approval."
SECRET_ADVICE: tuple[tuple[str, str], ...] = (
    (
        "secret-read",
        (
            "Secret files stay closed to the agent: read .env.example for the variable names, "
            "or ask the user for the value."
        ),
    ),
    (
        "secret-write",
        "The user creates and edits secret files: tell them which variable to add.",
    ),
    ("git-add-secret", "Keep the file in .gitignore; never stage it."),
)


def decide_bash(payload: Payload) -> Answer | None:
    """Return the guard answer for the Bash command in a PreToolUse payload, or None to allow it."""
    tool_input = cast(dict[str, str], payload["tool_input"])
    command = tool_input["command"]
    cwd = str(payload.get("cwd") or "")
    try:
        parsed = commands(command, cwd)
    except TooDeep:
        return Answer("ask", TOO_DEEP)
    except ValueError:
        findings = fallback(command, cwd)
    else:
        judged = (judge(item) for item in parsed)
        findings = [finding for finding in judged if finding is not None]
    return _secret_verdict(findings) or _commit_verdict(findings) or _loss_verdict(findings)


def _secret_verdict(findings: list[Finding]) -> Answer | None:
    """Deny the first secret read, secret write or staging of an ignored secret, in that order."""
    for name, advice in SECRET_ADVICE:
        for finding in findings:
            if name in (finding.kind, finding.operation):
                return Answer("deny", f"{finding.detail}. {advice}")
    return None


def _commit_verdict(findings: list[Finding]) -> Answer | None:
    """Deny a commit whose staged content holds a secret, naming each hit by rule and file."""
    for finding in findings:
        if finding.operation == "commit":
            hits = staged(finding.cwd, all_tracked="--all" in finding.targets)
            if hits:
                return Answer(
                    "deny",
                    f"The commit would add secrets: {', '.join(hits)}. Move each value to an "
                    "environment variable, unstage the file (git restore --staged <file>) and "
                    "commit again.",
                )
    return None


def _loss_verdict(findings: list[Finding]) -> Answer | None:
    """Ask before a destructive command loses work, naming the lost entries that damage.lost returns."""
    for finding in findings:
        if finding.kind == "destructive" or finding.operation == "unparsed":
            losses = lost(finding)
            if losses:
                return Answer(
                    "ask",
                    f"{finding.detail}: would lose {', '.join(losses)}. Needs the user's approval.",
                )
    return None
