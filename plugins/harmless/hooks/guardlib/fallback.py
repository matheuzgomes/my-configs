"""Regex fallback that classifies a command string the shell parser could not read."""

import re

from guardlib.rules import Finding

START = (
    r"(?:^|[;&|({\n`]|\$\()\s*"
    r"(?:(?:[A-Za-z_]\w*=\S*|sudo|env|time|command|exec|then|do|else"
    r"|xargs(?:\s+-\S+)*)\s+)*"
)
DESTRUCTIVE = re.compile(
    START
    + r"(?:"
    r"rm\s+(?:-\S+\s+)*-[a-zA-Z]*[rR]"
    r"|rm\s+(?:-\S+\s+)*--recursive"
    r"|find\s[^;&|\n]*-delete\b"
    r"|git\s+(?:-C\s+\S+\s+)?(?:reset\s+(?:\S+\s+)*--hard"
    r"|clean\s+(?:\S+\s+)*-[a-zA-Z]*f"
    r"|checkout\s+(?:--\s+)?\.(?:\s|$)"
    r"|restore\s+(?:--\S+\s+)*\.(?:\s|$)"
    r"|stash\s+(?:drop|clear)"
    r"|branch\s+-D"
    r"|push\s[^;&|\n]*(?:\s-f\b|--force(?!-with-lease)\b|\s\+\S))"
    r")"
)
LEASE = re.compile(START + r"git\s+(?:-C\s+\S+\s+)?push\s[^;&|\n]*--force-with-lease")
SECRET = re.compile(
    r"(?<![\w.$-])(?:\.env(?:\.(?!(?:example|sample|template|dist|defaults|schema)\b)[\w-]+)*"
    r"(?![\w.-])|\.envrc\b|\.netrc\b|\.pgpass\b|\.git-credentials\b"
    r"|id_(?:rsa|ed25519|ecdsa)(?!\.pub)\b|\.aws/credentials\b|credentials\.json\b"
    r"|[\w.-]*\.pem\b)"
)
META = re.compile(r"^\s*(?:ls|test|\[|stat|echo|printf|find|wc)\b")
NON_SECRET_GIT = re.compile(r"^\s*git\s+(?:rm|check-ignore|status)\b")
SEGMENT_SPLIT = re.compile(r"[;&|\n]+")


def _names_secret(command: str) -> bool:
    return any(
        SECRET.search(segment)
        and not META.match(segment)
        and not NON_SECRET_GIT.match(segment)
        for segment in SEGMENT_SPLIT.split(command)
    )


def fallback(command: str, cwd: str) -> list[Finding]:
    findings: list[Finding] = []
    if DESTRUCTIVE.search(command):
        findings.append(
            Finding("destructive", "unparsed", (), cwd, "unparsed destructive command")
        )
    if LEASE.search(command):
        findings.append(
            Finding("destructive", "unparsed", (), cwd, "unparsed destructive command")
        )
    if _names_secret(command):
        findings.append(
            Finding(
                "secret-read",
                "secret-path",
                (),
                cwd,
                "unparsed command names a secret file",
            )
        )
    return findings
