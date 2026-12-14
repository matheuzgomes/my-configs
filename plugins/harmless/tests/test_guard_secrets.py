"""Secret paths, secret-looking text and the secrets a git commit would add, with fake secrets built at test time."""

import random
import shutil
import string
import subprocess
import uuid
from pathlib import Path

import pytest
from guardlib import secrets

RNG = random.Random(7)
ALNUM = string.ascii_letters + string.digits
UPPER_BASE32 = string.ascii_uppercase + "234567"
DIGITS = string.digits
HEX = "0123456789abcdef"
RULE_LINE = "aws-access-key config.py:3"
SLEEP = shutil.which("sleep")
FINDING = '[{"RuleID":"x-rule","File":"a.py","StartLine":7}]'


def chars(count: int, alphabet: str = ALNUM) -> str:
    return "".join(RNG.choice(alphabet) for _ in range(count))


def aws_token() -> str:
    return "AKIA" + chars(16, UPPER_BASE32)


def token_text(token: str) -> str:
    return f'a = 1\nb = 2\naws = "{token}"\n'


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param(".env", True, id="env"),
        pytest.param("config/.env.local", True, id="env-suffix"),
        pytest.param("/home/u/.aws/credentials", True, id="aws-credentials"),
        pytest.param("~/.ssh/id_rsa", True, id="ssh-private-key"),
        pytest.param("key.pem", True, id="pem"),
        pytest.param("gcp-service-account.json", True, id="service-account"),
        pytest.param(".env*", True, id="env-glob"),
        pytest.param(".env.example", False, id="env-example"),
        pytest.param(".env.sample", False, id="env-sample"),
        pytest.param("id_rsa.pub", False, id="public-key"),
        pytest.param("environment.py", False, id="environment-module"),
        pytest.param("docs/env.md", False, id="env-doc"),
        pytest.param("/tmp/claude-eval-x/home/cwd/.env", True, id="env-under-tmp-is-still-secret"),
    ],
)
def test_secret_paths(path: str, *, expected: bool) -> None:
    assert secrets.is_secret_path(path) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("print(open('.env').read())", True, id="open-env"),
        pytest.param("*.env*", True, id="env-glob"),
        pytest.param("console.log(process.env.HOME)", False, id="process-env"),
        pytest.param("open('.env.example')", False, id="env-example"),
        pytest.param("os.environ['HOME']", False, id="os-environ"),
    ],
)
def test_secret_mentions(text: str, *, expected: bool) -> None:
    assert secrets.mentions_secret_path(text) is expected


FAKE_SECRETS = [
    pytest.param(aws_token(), "aws-access-key", id="aws"),
    pytest.param("ghp_" + chars(36), "github-token", id="github-token"),
    pytest.param("xoxb-" + chars(11, DIGITS) + "-" + chars(12, DIGITS) + "-" + chars(24), "slack-token", id="slack-token"),
    pytest.param(
        f"https://hooks.slack.com/services/T{chars(9)}/B{chars(9)}/{chars(24)}", "slack-webhook", id="slack-webhook"
    ),
    pytest.param("sk_live_" + chars(24), "stripe-key", id="stripe"),
    pytest.param("-" * 5 + "BEGIN RSA PRIVATE KEY" + "-" * 5, "private-key", id="private-key-header"),
    pytest.param("AIza" + chars(35), "google-api-key", id="google-api-key"),
    pytest.param("sk-ant-api03-" + chars(93), "anthropic-key", id="anthropic"),
    pytest.param("sk-proj-" + chars(48) + "T3BlbkFJ" + chars(48), "openai-key", id="openai"),
    pytest.param("SG." + chars(22) + "." + chars(43), "sendgrid-key", id="sendgrid"),
    pytest.param("eyJ" + chars(20) + ".eyJ" + chars(20) + "." + chars(43), "jwt", id="jwt"),
    pytest.param(f"mongodb+srv://app:{chars(16)}@cluster0.{chars(9)}.mongodb.net/prod", "uri-credentials", id="mongo-uri"),
]


@pytest.mark.parametrize(("text", "rule"), FAKE_SECRETS)
def test_fake_secrets_match_their_rule(text: str, rule: str) -> None:
    assert secrets.scan(text) == [rule]


NEGATIVES = [
    pytest.param('API_KEY = "changeme"\nSECRET_KEY = "your-secret-here"', id="placeholder"),
    pytest.param('password = os.environ["DB_PASSWORD"]\ntoken = settings.api_token', id="env-lookup"),
    pytest.param("AKIAIOSFODNN7EXAMPLE", id="aws-docs-example"),
    pytest.param(f'request_id = "{uuid.UUID(int=RNG.getrandbits(128))}"', id="uuid"),
    pytest.param(f'sha256 = "{chars(64, HEX)}"', id="hash"),
    pytest.param("token: ${{ secrets.GITHUB_TOKEN }}", id="actions-secret"),
    pytest.param('MONGO_URI = "mongodb://localhost:27017/t"', id="local-mongo"),
    pytest.param('MONGO_URI = "mongodb://u:secret@h:1/db"', id="placeholder-uri"),
    pytest.param("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + chars(43) + " user@host", id="public-key"),
]


@pytest.mark.parametrize("text", NEGATIVES)
def test_harmless_text_has_no_rule(text: str) -> None:
    assert secrets.scan(text) == []


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def new_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    return repo


def write_and_stage(repo: Path, text: str) -> None:
    (repo / "config.py").write_text(text, encoding="utf-8")
    git(repo, "add", "config.py")


def commit(repo: Path) -> None:
    git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false", "commit", "-qm", "init")


def write_script(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "bin"
    directory.mkdir()
    git_binary = shutil.which("git")
    assert git_binary is not None
    (directory / "git").symlink_to(Path(git_binary))
    monkeypatch.setenv("PATH", str(directory))
    return directory


@pytest.mark.usefixtures("bin_dir")
def test_staged_line_names_rule_and_line_without_the_value(tmp_path: Path) -> None:
    repo = new_repo(tmp_path)
    token = aws_token()
    write_and_stage(repo, token_text(token))
    found = secrets.staged(str(repo), all_tracked=False)
    assert found == [RULE_LINE]
    assert token not in "".join(found)


@pytest.mark.usefixtures("bin_dir")
def test_unstaged_edit_counts_only_with_all_tracked(tmp_path: Path) -> None:
    repo = new_repo(tmp_path)
    write_and_stage(repo, "a = 1\n")
    commit(repo)
    (repo / "config.py").write_text(token_text(aws_token()), encoding="utf-8")
    assert secrets.staged(str(repo), all_tracked=False) == []
    assert secrets.staged(str(repo), all_tracked=True) == [RULE_LINE]


@pytest.mark.parametrize(
    ("body", "timeout", "expected"),
    [
        pytest.param(f"printf '%s' '{FINDING}'", 20, [RULE_LINE, "x-rule a.py:7"], id="finding"),
        pytest.param("echo 'not json'", 20, [RULE_LINE], id="not-json"),
        pytest.param(f"exec {SLEEP} 5", 0.2, [RULE_LINE], id="timeout"),
    ],
)
def test_gitleaks_adds_findings_or_leaves_the_stdlib_result(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch, body: str, timeout: float, expected: list[str]
) -> None:
    monkeypatch.setattr(secrets, "GITLEAKS_TIMEOUT", timeout)
    write_script(bin_dir / "gitleaks", body)
    repo = new_repo(tmp_path)
    write_and_stage(repo, token_text(aws_token()))
    assert secrets.staged(str(repo), all_tracked=False) == expected


@pytest.mark.parametrize("all_tracked", [pytest.param(False, id="staged"), pytest.param(True, id="all-tracked")])
def test_a_folder_that_is_not_a_repository_has_no_findings(tmp_path: Path, *, all_tracked: bool) -> None:
    assert secrets.staged(str(tmp_path), all_tracked=all_tracked) == []


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("os.environ", False, id="python-environ"),
        pytest.param("[.environment,.ref]", False, id="jq-environment-field"),
        pytest.param("quality_gates.environment.x_get", False, id="dotted-module"),
        pytest.param("prod.env", True, id="named-env-file"),
        pytest.param("a/.env.production", True, id="env-with-suffix"),
        pytest.param(".env*", True, id="unexpanded-glob"),
    ],
)
def test_env_names_match_whole_segments(path: str, *, expected: bool) -> None:
    assert secrets.is_secret_path(path) is expected
