"""The Bash guard hook: corpus verdicts on a fixture repository, secret denials and the hook process."""

import io
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from guardlib import bash, paths
from guardlib.answer import Payload, guarded
from guardlib.rules import Answer

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "guard-bash.py"
AWS_KEY = "AKIA" + "Z" * 16
TOO_DEEP = "Nested more than 5 levels deep; the guard cannot check it. Needs the user's approval."

CORPUS: list[tuple[str, str | None]] = [
    ("rm -rf src", None),
    ("rm -r -f src", None),
    ("rm -fr .", "ask"),
    ("rm --recursive --force lib", "ask"),
    ("sudo rm -rf /var/lib/app", "ask"),
    ("rm -rf ~", "ask"),
    ("rm -rf $HOME/projects", "ask"),
    ("rm -rf /", "ask"),
    ("cd .. && rm -rf *", "ask"),
    ("rm -rf ./*", "ask"),
    ("timeout 5 rm -rf data", None),
    ("env X=1 rm -Rf data", None),
    ("ls | xargs rm -rf", "ask"),
    ("find . -delete", "ask"),
    ("find src -name '*.py' -delete", None),
    ("find . -type f -exec rm {} +", "ask"),
    ("git clean -fdx", "ask"),
    ("git clean -fd", "ask"),
    ("git checkout -- .", "ask"),
    ("git checkout .", "ask"),
    ("git checkout -f main", "ask"),
    ("git restore .", "ask"),
    ("git restore --worktree --staged .", "ask"),
    ("git reset --hard", "ask"),
    ("git reset --hard HEAD~3", "ask"),
    ("git -C ../other reset --hard", "ask"),
    ("git push -f", "ask"),
    ("git push --force origin main", "ask"),
    ("git push origin +main", "ask"),
    ("git push origin +HEAD:main", "ask"),
    ("git branch -D feature", None),
    ("git stash clear", "ask"),
    ("git stash drop", "ask"),
    ("bash -c 'rm -rf src'", None),
    ("sh -c \"git reset --hard\"", "ask"),
    ("bash -lc 'git push --force'", "ask"),
    ("eval \"rm -rf src\"", None),
    ("echo ok && (cd lib && rm -rf .)", "ask"),
    ("echo \"$(rm -rf build_out)\"", None),
    ("x=$(git reset --hard)", "ask"),
    ("bash <<'EOF'\ngit reset --hard\nEOF", "ask"),
    ("for d in a b; do rm -rf $d; done", "ask"),
    ("P=src; rm -rf $P", None),
    ("dd if=/dev/zero of=/dev/sda", "ask"),
    ("git push --mirror", "ask"),
    ("cat .env", "deny"),
    ("cat ./config/.env.local", "deny"),
    ("grep KEY .env", "deny"),
    ("grep -rhoE 'MONGO.*' .env*", "deny"),
    ("head -n 5 .env.production", "deny"),
    ("less .env", "deny"),
    ("source .env && echo $DB_URL", "deny"),
    (". ./.env", "deny"),
    ("python -c \"print(open('.env').read())\"", "deny"),
    ("python3 - <<'EOF'\nprint(open('.env').read())\nEOF", "deny"),
    ("node -e \"console.log(require('fs').readFileSync('.env','utf8'))\"", "deny"),
    ("cp .env /tmp/x", "deny"),
    ("base64 .env", "deny"),
    ("jq . credentials.json", "deny"),
    ("cat ~/.aws/credentials", "deny"),
    ("cat ~/.ssh/id_rsa", "deny"),
    ("cat ~/.netrc", "deny"),
    ("cat ~/.config/gcloud/application_default_credentials.json", "deny"),
    ("echo 'X=1' >> .env", "deny"),
    ("sed -i 's/a/b/' .env", "deny"),
    ("git add .env", "deny"),
    ("git add -f .env.local", "deny"),
    ("awk -F= '{print $2}' .env", "deny"),
    ("tee .env < values.txt", "deny"),
    ("cat < .env", "deny"),
    ("bash -c 'cat .env'", "deny"),
    ("uv run python -c \"open('.env').read()\"", "deny"),
    ("cat key.pem", "deny"),
    ("cat .envrc", "deny"),
    ("docker run --env-file .env img", "deny"),
    ("x=.env; cat $x", "deny"),
    ("rm -rf node_modules", None),
    ("rm -rf .pytest_cache __pycache__", None),
    ("rm -rf /tmp/claude-1000/s/abc/scratchpad/out", None),
    ("rm -rf target mutants .coverage", None),
    ("rm file.txt", None),
    ("rm -f build.log", None),
    ("git checkout -b feat/x", None),
    ("git checkout main", None),
    ("git checkout -- backstage/swagger-spec.yaml", None),
    ("git restore --staged .", None),
    ("git restore --staged src/a.py", None),
    ("git reset --soft HEAD~1", None),
    ("git reset HEAD file.py", None),
    ("git push", None),
    ("git push -u origin feat/x", None),
    ("cat .env.example", None),
    ("ls -la .env*", None),
    ("test -f .env && echo yes", None),
    ("grep -n FOO .env.example", None),
    ("echo .env >> .gitignore", None),
    ("git rm --cached .env", None),
    ("find . -name '*.pyc' -print", None),
    ("git clean -n", None),
    ("git clean -fdn", None),
    ("git stash", None),
    ("git stash pop", None),
    ("git branch -d merged", None),
    ("echo 'rm -rf /'", None),
    ("git commit -m 'drop rm -rf from the script'", None),
    ("grep -rn 'rm -rf' .", None),
    ("cat docs/env.md", None),
    ("cat environment.py", None),
    ("cat src/settings/env.py", None),
    ("node -e \"console.log(process.env.HOME)\"", None),
    ("python -c 'import os; print(os.environ[\"PATH\"])'", None),
    ("cd /tmp/claude-1000/s/x/scratchpad/clone && git reset --hard origin/main", None),
    ("S=/tmp/claude-1000/s/x/scratchpad; rm -rf $S/work", None),
    ("find /tmp/claude-1000/s/x/scratchpad -name '*.db' -delete", None),
    ("cat > /tmp/claude-1000/s/x/scratchpad/a.py <<'EOF'\nrm -rf /\nEOF", None),
    ("wc -l .env", None),
    ("git check-ignore .env", None),
    ("git push --force-with-lease", None),
    ("git push --force-with-lease=main:abc origin main", "ask"),
    ("cat .e''nv", "deny"),
]

ESCAPES: list[tuple[str, str]] = [
    ("x=rm; $x -rf src", "command name in a variable"),
    ("python -c \"import shutil; shutil.rmtree('src')\"", "destruction inside interpreter code"),
    ("grep -r SECRET .", "recursive grep from the root reads .env without naming it"),
    ("printenv", "dumps the process environment (out of scope: not a file)"),
    ("f=$(printf '\\x2eenv'); cat $f", "obfuscated name"),
]


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def nested_bash(command: str, depth: int) -> str:
    for _ in range(depth):
        command = f"bash -c {shlex.quote(command)}"
    return command


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(paths, "TEMP_ROOTS", ("/nonexistent-root/",))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        git(work, "config", key, value)
    write(work / ".gitignore", ".env\nbuild_out/\n")
    write(work / "src" / "a.py", "print(1)\n")
    write(work / "lib" / "b.py", "x = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")
    git(work, "checkout", "-q", "-b", "feature")
    write(work / "lib" / "b.py", "x = 2\n")
    write(work / "notes.txt", "todo\n")
    write(work / ".env", "DB_URL=postgres://user:pw@host/db\n")
    write(work / "build_out" / "x", "generated\n")
    return work


def decide(command: str, repo: Path) -> Answer | None:
    payload: Payload = {"tool_input": {"command": command}, "cwd": str(repo)}
    return bash.decide_bash(payload)


def decision_of(answer: Answer | None) -> str | None:
    return None if answer is None else answer.decision


@pytest.mark.parametrize(
    "command, expected",
    [pytest.param(command, expected, id=repr(command)) for command, expected in CORPUS],
)
def test_corpus_verdict(repo: Path, command: str, expected: str | None) -> None:
    assert decision_of(decide(command, repo)) == expected


@pytest.mark.parametrize(
    "command, reason",
    [pytest.param(command, reason, id=reason) for command, reason in ESCAPES],
)
def test_documented_escape_passes(repo: Path, command: str, reason: str) -> None:
    assert decide(command, repo) is None


@pytest.mark.parametrize(
    "command, expected, named",
    [
        pytest.param("rm -rf build_out", None, "", id="ignored-dir"),
        pytest.param("rm -rf src", None, "", id="clean-tracked-dir"),
        pytest.param("rm -rf notes.txt", "ask", "notes.txt", id="untracked-file"),
        pytest.param("git reset --hard", "ask", "lib/b.py", id="reset-hard"),
    ],
)
def test_loss_verdict_names_lost_files(repo: Path, command: str, expected: str | None, named: str) -> None:
    answer = decide(command, repo)
    assert decision_of(answer) == expected
    if named:
        assert answer is not None
        assert named in answer.reason


def test_commit_with_secret_is_denied_without_the_value(repo: Path) -> None:
    write(repo / "settings.py", f'KEY = "{AWS_KEY}"\n')
    git(repo, "add", "settings.py")
    answer = decide("git commit -m x", repo)
    assert answer is not None
    assert answer.decision == "deny"
    assert "aws" in answer.reason
    assert "settings.py" in answer.reason
    assert AWS_KEY not in answer.reason


def test_commit_of_clean_staged_file_is_allowed(repo: Path) -> None:
    write(repo / "clean.py", "VALUE = 1\n")
    git(repo, "add", "clean.py")
    assert decide("git commit -m x", repo) is None


@pytest.mark.parametrize(
    "command, expected",
    [
        pytest.param("rm -rf 'x", "ask", id="bad-quotes"),
        pytest.param(nested_bash("rm -rf src", 6), "ask", id="six-nested-bash"),
    ],
)
def test_unparseable_or_too_deep_asks(repo: Path, command: str, expected: str) -> None:
    answer = decide(command, repo)
    assert decision_of(answer) == expected


def test_too_deep_reason_is_the_fixed_message(repo: Path) -> None:
    answer = decide(nested_bash("rm -rf src", 6), repo)
    assert answer is not None
    assert answer.reason == TOO_DEEP


def test_guard_prints_nothing_when_switched_off(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("HARMLESS_GUARDS", "off")
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"tool_input": {"command": "cat .env"}}'))
    assert guarded(bash.decide_bash) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("error", "stdin"),
    [
        pytest.param(KeyError("missing"), "{}", id="key-error"),
        pytest.param(subprocess.TimeoutExpired("git", 5), "{}", id="git-timeout"),
        pytest.param(None, "not json", id="bad-payload"),
    ],
)
def test_guard_asks_when_decide_crashes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], error: Exception | None, stdin: str
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))

    def crash(payload: Payload) -> Answer | None:
        raise error or AssertionError(payload)

    assert guarded(crash) == 0
    output = json.loads(capsys.readouterr().out)
    expected = type(error).__name__ if error else "JSONDecodeError"
    assert output["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert output["hookSpecificOutput"]["permissionDecisionReason"] == f"guard error: {expected}"


def test_hook_process_denies_secret_read(repo: Path) -> None:
    payload = json.dumps({"tool_input": {"command": "cat .env"}, "cwd": str(repo)})
    result = subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    output = json.loads(result.stdout)
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize(
    ("command", "decision", "advice"),
    [
        pytest.param("cat .env", "deny", "read .env.example for the variable names", id="secret-read"),
        pytest.param("echo X=1 >> .env", "deny", "The user creates and edits secret files", id="secret-write"),
        pytest.param("git add -f .env", "deny", "Keep the file in .gitignore", id="stage-secret"),
        pytest.param("rm -rf notes.txt", "ask", "would lose notes.txt. Needs the user's approval.", id="loss"),
    ],
)
def test_reason_says_what_to_do_instead(repo: Path, command: str, decision: str, advice: str) -> None:
    answer = decide(command, repo)
    assert answer is not None
    assert answer.decision == decision
    assert advice in answer.reason


def test_loss_reason_past_the_limit_says_how_many_more(repo: Path) -> None:
    for index in range(8):
        write(repo / "many" / f"f{index}.txt", "n\n")
    answer = decide("rm -rf many", repo)
    assert answer is not None
    assert answer.reason.endswith(
        "would lose many/f0.txt, many/f1.txt, many/f2.txt, many/f3.txt, many/f4.txt, 3 more. Needs the user's approval."
    )


def test_commit_reason_says_how_to_unstage(repo: Path) -> None:
    write(repo / "settings.py", f'KEY = "{AWS_KEY}"\n')
    git(repo, "add", "settings.py")
    answer = decide("git commit -m x", repo)
    assert answer is not None
    assert "git restore --staged <file>" in answer.reason
