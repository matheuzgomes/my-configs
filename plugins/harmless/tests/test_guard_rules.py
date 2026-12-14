import pytest
from guardlib.fallback import fallback
from guardlib.rules import Finding, judge
from guardlib.shell import Command

Outcome = tuple[str, str, tuple[str, ...], str] | None


def _outcome(finding: Finding | None) -> Outcome:
    if finding is None:
        return None
    return (finding.kind, finding.operation, finding.targets, finding.cwd)


def _argv_outcome(argv: tuple[str, ...]) -> Outcome:
    return _outcome(judge(Command(argv=argv, cwd="/r", redirects=(), code=None)))


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ("rm", "-rf", "src"),
            ("destructive", "rm", ("src",), "/r"),
            id="rm-rf",
        ),
        pytest.param(
            ("rm", "-r", "-f", "src"),
            ("destructive", "rm", ("src",), "/r"),
            id="rm-r-f-separate",
        ),
        pytest.param(
            ("rm", "--recursive", "x"),
            ("destructive", "rm", ("x",), "/r"),
            id="rm-recursive-long",
        ),
        pytest.param(
            ("rm", "-fR", "x"),
            ("destructive", "rm", ("x",), "/r"),
            id="rm-fR-combined",
        ),
        pytest.param(("rm", "file.txt"), None, id="rm-plain-file"),
        pytest.param(("rm", "-f", "a.log"), None, id="rm-force-only"),
        pytest.param(
            ("find", ".", "-delete"),
            ("destructive", "find-delete", (".",), "/r"),
            id="find-delete-root",
        ),
        pytest.param(
            ("find", "src", "-name", "*.py", "-delete"),
            ("destructive", "find-delete", ("src",), "/r"),
            id="find-delete-filtered",
        ),
        pytest.param(
            ("find", ".", "-type", "f", "-exec", "rm", "{}", "+"),
            ("destructive", "find-delete", (".",), "/r"),
            id="find-exec-rm",
        ),
        pytest.param(
            ("find", ".", "-name", "*.pyc", "-print"),
            None,
            id="find-print",
        ),
        pytest.param(
            ("dd", "if=/dev/zero", "of=/dev/sda"),
            ("destructive", "device", (), "/r"),
            id="dd-device",
        ),
        pytest.param(("mkfs.ext4", "/dev/sdb"), ("destructive", "device", (), "/r"), id="mkfs"),
        pytest.param(
            ("git", "push", "-f"),
            ("destructive", "push-force", (), "/r"),
            id="push-f",
        ),
        pytest.param(
            ("git", "push", "--force", "origin", "main"),
            ("destructive", "push-force", ("origin", "main"), "/r"),
            id="push-force-remote",
        ),
        pytest.param(
            ("git", "push", "origin", "+main"),
            ("destructive", "push-force", ("origin", "+main"), "/r"),
            id="push-plus-refspec",
        ),
        pytest.param(
            ("git", "push", "origin", ":old"),
            ("destructive", "push-force", ("origin", ":old"), "/r"),
            id="push-delete-refspec",
        ),
        pytest.param(
            ("git", "push", "--mirror"),
            ("destructive", "push-force", (), "/r"),
            id="push-mirror",
        ),
        pytest.param(
            ("git", "push", "origin", "--delete", "b"),
            ("destructive", "push-force", ("origin", "b"), "/r"),
            id="push-delete-flag",
        ),
        pytest.param(
            ("git", "push", "--force-with-lease"),
            ("destructive", "push-lease", (), "/r"),
            id="push-lease",
        ),
        pytest.param(
            ("git", "push", "--force-with-lease=main:abc", "origin", "main"),
            ("destructive", "push-lease", ("origin", "main"), "/r"),
            id="push-lease-value",
        ),
        pytest.param(("git", "push"), None, id="push-plain"),
        pytest.param(("git", "push", "-u", "origin", "feat"), None, id="push-upstream"),
        pytest.param(
            ("git", "reset", "--hard"),
            ("destructive", "reset-hard", (), "/r"),
            id="reset-hard",
        ),
        pytest.param(
            ("git", "-C", "../o", "reset", "--hard"),
            ("destructive", "reset-hard", (), "/o"),
            id="reset-hard-dash-c",
        ),
        pytest.param(("git", "reset", "--soft", "HEAD~1"), None, id="reset-soft"),
        pytest.param(
            ("git", "checkout", "."),
            ("destructive", "checkout-tree", (), "/r"),
            id="checkout-dot",
        ),
        pytest.param(
            ("git", "checkout", "--", "."),
            ("destructive", "checkout-tree", (), "/r"),
            id="checkout-dash-dot",
        ),
        pytest.param(
            ("git", "checkout", "-f", "main"),
            ("destructive", "checkout-tree", (), "/r"),
            id="checkout-force",
        ),
        pytest.param(("git", "checkout", "--", "a.yaml"), None, id="checkout-file"),
        pytest.param(("git", "checkout", "-b", "x"), None, id="checkout-branch"),
        pytest.param(
            ("git", "restore", "."),
            ("destructive", "restore-tree", (), "/r"),
            id="restore-dot",
        ),
        pytest.param(
            ("git", "restore", "--worktree", "--staged", "."),
            ("destructive", "restore-tree", (), "/r"),
            id="restore-worktree-and-staged",
        ),
        pytest.param(("git", "restore", "--staged", "."), None, id="restore-staged-only"),
        pytest.param(
            ("git", "clean", "-fdx"),
            ("destructive", "clean", ("-fdx",), "/r"),
            id="clean-fdx",
        ),
        pytest.param(
            ("git", "clean", "-f"),
            ("destructive", "clean", ("-f",), "/r"),
            id="clean-f",
        ),
        pytest.param(("git", "clean", "-n"), None, id="clean-dry-run"),
        pytest.param(("git", "clean", "-fdn"), None, id="clean-fdn-dry-run"),
        pytest.param(
            ("git", "branch", "-D", "feat"),
            ("destructive", "branch-delete", ("feat",), "/r"),
            id="branch-D",
        ),
        pytest.param(
            ("git", "branch", "-d", "-f", "feat"),
            ("destructive", "branch-delete", ("feat",), "/r"),
            id="branch-d-force",
        ),
        pytest.param(("git", "branch", "-d", "merged"), None, id="branch-d-merged"),
        pytest.param(
            ("git", "stash", "drop"),
            ("destructive", "stash-drop", (), "/r"),
            id="stash-drop",
        ),
        pytest.param(
            ("git", "stash", "clear"),
            ("destructive", "stash-drop", (), "/r"),
            id="stash-clear",
        ),
        pytest.param(("git", "stash", "pop"), None, id="stash-pop"),
    ],
)
def test_destructive_commands(argv: tuple[str, ...], expected: Outcome) -> None:
    assert _argv_outcome(argv) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ("git", "add", ".env"),
            ("secret-commit", "git-add-secret", (".env",), "/r"),
            id="add-env",
        ),
        pytest.param(
            ("git", "add", "-f", ".env.local"),
            ("secret-commit", "git-add-secret", (".env.local",), "/r"),
            id="add-env-local-forced",
        ),
        pytest.param(("git", "add", "src"), None, id="add-source"),
        pytest.param(
            ("git", "commit", "-m", "x"),
            ("secret-commit", "commit", (), "/r"),
            id="commit-message",
        ),
        pytest.param(
            ("git", "commit", "-am", "x"),
            ("secret-commit", "commit", ("--all",), "/r"),
            id="commit-all-combined",
        ),
        pytest.param(
            ("git", "rm", "--cached", ".env"),
            None,
            id="rm-cached-env",
        ),
        pytest.param(("git", "check-ignore", ".env"), None, id="check-ignore-env"),
    ],
)
def test_git_secret_commands(argv: tuple[str, ...], expected: Outcome) -> None:
    assert _argv_outcome(argv) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ("cat", ".env"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="cat-env",
        ),
        pytest.param(
            ("grep", "KEY", ".env"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="grep-pattern-then-env",
        ),
        pytest.param(
            ("head", ".env.production"),
            ("secret-read", "secret-path", (".env.production",), "/r"),
            id="head-env-production",
        ),
        pytest.param(
            ("source", ".env"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="source-env",
        ),
        pytest.param(
            ("cp", ".env", "/x"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="cp-env",
        ),
        pytest.param(
            ("base64", ".env"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="base64-env",
        ),
        pytest.param(
            ("jq", ".", "credentials.json"),
            ("secret-read", "secret-path", ("credentials.json",), "/r"),
            id="jq-credentials",
        ),
        pytest.param(
            ("docker", "run", "--env-file", ".env", "img"),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="docker-env-file",
        ),
        pytest.param(
            ("grep", "-r", "--include=*.env*", "X", "."),
            ("secret-read", "secret-path", ("*.env*",), "/r"),
            id="grep-include-glob",
        ),
        pytest.param(("cat", ".env.example"), None, id="cat-example"),
        pytest.param(("ls", "-la", ".env*"), None, id="ls-glob"),
        pytest.param(("test", "-f", ".env"), None, id="test-env"),
        pytest.param(("wc", "-l", ".env"), None, id="wc-env"),
        pytest.param(("grep", "-n", "FOO", ".env.example"), None, id="grep-example"),
        pytest.param(("jq", ".env", "x.json"), None, id="jq-pattern-only"),
        pytest.param(("grep", "\\.env", "notes.md"), None, id="grep-escaped-pattern"),
        pytest.param(("for", "c", "in", "git status && cat .env"), None, id="for-loop-words"),
        pytest.param(("cat", "environment.py"), None, id="cat-environment-module"),
        pytest.param(("echo", "hi"), None, id="echo-plain"),
    ],
)
def test_secret_reads_by_operand(argv: tuple[str, ...], expected: Outcome) -> None:
    assert _argv_outcome(argv) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        pytest.param(
            Command(argv=("cat",), cwd="/r", redirects=(("<", ".env"),), code=None),
            ("secret-read", "secret-path", (".env",), "/r"),
            id="input-redirect-env",
        ),
        pytest.param(
            Command(argv=("echo", "X=1"), cwd="/r", redirects=((">>", ".env"),), code=None),
            ("secret-write", "secret-path", (".env",), "/r"),
            id="append-redirect-env",
        ),
        pytest.param(
            Command(argv=("echo", ".env"), cwd="/r", redirects=((">>", ".gitignore"),), code=None),
            None,
            id="append-gitignore",
        ),
        pytest.param(
            Command(
                argv=("python3",),
                cwd="/r",
                redirects=(),
                code="print(open('.env').read())",
            ),
            ("secret-read", "secret-path", (), "/r"),
            id="python-code-reads-env",
        ),
        pytest.param(
            Command(argv=("python3",), cwd="/r", redirects=(), code="print(1)"),
            None,
            id="python-code-plain",
        ),
    ],
)
def test_redirects_and_interpreter_code(command: Command, expected: Outcome) -> None:
    assert _outcome(judge(command)) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        pytest.param(
            "rm -rf 'x",
            [("destructive", "unparsed", (), "/r")],
            id="unclosed-rm-rf",
        ),
        pytest.param(
            "git push --force-with-lease",
            [("destructive", "unparsed", (), "/r")],
            id="unclosed-lease-push",
        ),
        pytest.param(
            "cat .env 'x",
            [("secret-read", "secret-path", (), "/r")],
            id="unclosed-cat-env",
        ),
        pytest.param("echo 'x", [], id="unclosed-echo"),
    ],
)
def test_fallback_on_unparsed_text(command: str, expected: list[Outcome]) -> None:
    assert [_outcome(finding) for finding in fallback(command, "/r")] == expected
