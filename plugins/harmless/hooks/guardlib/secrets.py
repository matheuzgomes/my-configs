"""Secret paths, secret-looking text and the secrets a git commit would add."""

import json
import re
import shutil
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any


TEMPLATES: tuple[str, ...] = ("example", "sample", "template", "dist", "defaults", "schema")
GITLEAKS_TIMEOUT: float = 20
GITLEAKS_CONFIG: Path = Path(__file__).resolve().parent / "gitleaks.toml"
SECRET_NAMES: frozenset[str] = frozenset(
    {
        ".envrc", ".netrc", ".pgpass", ".pypirc", ".npmrc", ".git-credentials",
        "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".env*", "*.env*",
    }
)
SECRET_SUFFIXES: tuple[str, ...] = (".pem", ".p12", ".pfx", ".jks", ".keystore")
SECRET_TAILS: tuple[str, ...] = (".aws/credentials", ".kube/config", ".docker/config.json")
SECRET_GLOBS: tuple[str, ...] = (
    ".env", ".env.*", "*.env", "*.env.*", "*credentials.json", "*service-account*.json", "*service_account*.json",
)
TEMPLATE_TAILS: tuple[str, ...] = tuple(f".{name}" for name in TEMPLATES)
SECRET_TEXT: re.Pattern[str] = re.compile(
    r"(?<![\w.$-])(?:"
    r"\.env(?:\.(?!(?:" + "|".join(TEMPLATES) + r")\b)[\w-]+)*(?![\w.-])"
    r"|\.envrc\b|\.netrc\b|\.pgpass\b|\.pypirc\b|\.git-credentials\b|\.npmrc\b"
    r"|id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub)\b"
    r"|[\w.-]*\.(?:pem|p12|pfx|jks|keystore)\b"
    r"|\.aws/credentials\b|\.kube/config\b|\.docker/config\.json\b"
    r"|application_default_credentials\.json\b|credentials\.json\b|[\w-]*service[-_]account[\w-]*\.json\b"
    r")"
)
SECRET_GLOB_TEXT: re.Pattern[str] = re.compile(r"(?<![\w.-])\.env\*")
RULES: dict[str, str] = {
    "aws-access-key": r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}\b(?<!AKIAIOSFODNN7EXAMPLE)",
    "github-token": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_\w{82}\b",
    "slack-token": r"\bxox[baprs]-[0-9A-Za-z-]{10,}",
    "slack-webhook": r"\bhttps://hooks\.slack\.com/services/T\w+/B\w+/\w+",
    "stripe-key": r"\b(?:sk|rk)_live_[0-9A-Za-z]{24,}",
    "private-key": r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----",
    "google-api-key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "anthropic-key": r"\bsk-ant-(?:api|admin)\d\d-[A-Za-z0-9_-]{80,}",
    "openai-key": r"\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}T3BlbkFJ[A-Za-z0-9_-]{20,}",
    "sendgrid-key": r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b",
    "jwt": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{20,}",
    "uri-credentials": (
        r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:"
        r"(?!(?:\$|\{|<|(?:secret|password|pass|changeme|example|test|dummy|x{3,}|\*{3,})@))"
        r"[^\s@/'\"]{6,}@(?!localhost|127\.0\.0\.1|0\.0\.0\.0|db:|mongo:|postgres:)[^\s/'\":]+"
    ),
}
RULE_IDS: tuple[str, ...] = tuple(RULES)
RULE_PATTERN: re.Pattern[str] = re.compile("|".join(f"({RULES[rule]})" for rule in RULE_IDS))
HUNK_START: re.Pattern[str] = re.compile(r" \+(\d+)")


def is_secret_path(path: str) -> bool:
    """True when the path names a secret file: env files, keys, credential stores, cloud configs, wherever it lives."""
    name = PurePosixPath(path).name
    return (
        name in SECRET_NAMES
        or name.endswith(SECRET_SUFFIXES)
        or _ends_with_tail(path)
        or _matches_secret_glob(name)
    )


def mentions_secret_path(text: str) -> bool:
    """True when free text, such as interpreter code, a glob or a grep include, names a secret file."""
    return SECRET_TEXT.search(text) is not None or SECRET_GLOB_TEXT.search(text) is not None


def scan(text: str) -> list[str]:
    """The unique rule ids that match the text, in first-seen order. Matched values are never returned."""
    hits = [RULE_IDS[match.lastindex - 1] for match in RULE_PATTERN.finditer(text) if match.lastindex is not None]
    return list(dict.fromkeys(hits))


def staged(cwd: str, *, all_tracked: bool) -> list[str]:
    """`<rule> <file>:<line>` for every secret the commit would add; gitleaks findings join when it is installed."""
    diff = _diff(cwd, all_tracked=all_tracked)
    if diff is None:
        return []
    hits = [f"{rule} {path}:{number}" for path, number, text in _added_lines(diff) for rule in scan(text)]
    hits.extend(_gitleaks(cwd))
    return list(dict.fromkeys(hits))


def _ends_with_tail(path: str) -> bool:
    return any(("/" + path).endswith("/" + tail) for tail in SECRET_TAILS)


def _matches_secret_glob(name: str) -> bool:
    return not name.endswith(TEMPLATE_TAILS) and any(fnmatchcase(name, glob) for glob in SECRET_GLOBS)


def _diff(cwd: str, *, all_tracked: bool) -> str | None:
    if all_tracked:
        head = _git_diff(cwd, "HEAD")
        if head is not None:
            return head
    return _git_diff(cwd, "--cached")


def _git_diff(cwd: str, base: str) -> str | None:
    done = subprocess.run(
        ["git", "-C", cwd, "diff", base, "-U0", "--no-color"], capture_output=True, text=True, check=False
    )
    return done.stdout if done.returncode == 0 else None


def _added_lines(diff: str) -> list[tuple[str, int, str]]:
    added: list[tuple[str, int, str]] = []
    path = ""
    number = 0
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
            number = _hunk_start(line)
        elif in_hunk and line.startswith("+"):
            added.append((path, number, line[1:]))
            number += 1
        elif not in_hunk and line.startswith("+++ b/"):
            path = line.removeprefix("+++ b/")
    return added


def _hunk_start(header: str) -> int:
    match = HUNK_START.search(header)
    return int(match.group(1)) if match is not None else 0


def _gitleaks(cwd: str) -> list[str]:
    binary = shutil.which("gitleaks")
    if binary is None:
        return []
    command = [
        binary, "git", "--staged", "--no-banner", "--redact", "--report-format", "json",
        "--report-path", "/dev/stdout", "--exit-code", "0", "--log-level", "error",
        "--config", str(GITLEAKS_CONFIG), cwd,
    ]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=GITLEAKS_TIMEOUT, check=False)
        findings: list[dict[str, Any]] = json.loads(done.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return [f"{item['RuleID']} {item['File']}:{item['StartLine']}" for item in findings]
