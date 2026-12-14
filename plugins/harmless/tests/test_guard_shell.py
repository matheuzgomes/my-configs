"""Tests for guardlib.shell: the simple commands a Bash command runs."""

import shlex

import pytest
from guardlib.shell import Command, TooDeep, commands

RM_SRC: tuple[str, ...] = ("rm", "-rf", "src")
RM_D: tuple[str, ...] = ("rm", "-rf", "d")


def nest(code: str, levels: int) -> str:
    for _ in range(levels):
        code = f"bash -c {shlex.quote(code)}"
    return code


def argvs(script: str, cwd: str) -> list[tuple[str, ...]]:
    return [command.argv for command in commands(script, cwd)]


def test_plain_command_keeps_argv_and_cwd() -> None:
    assert commands("rm -r -f src", "/r") == [Command(("rm", "-r", "-f", "src"), "/r", (), None)]


def test_cd_moves_the_cwd_of_later_commands() -> None:
    assert commands("cd lib && rm -rf .", "/r") == [Command(("rm", "-rf", "."), "/r/lib", (), None)]


def test_subshell_runs_its_command() -> None:
    assert commands("( rm -rf src )", "/r") == [Command(RM_SRC, "/r", (), None)]


def test_subshell_keeps_its_cd() -> None:
    assert commands("echo ok && (cd lib && rm -rf .)", "/r") == [
        Command(("echo", "ok"), "/r", (), None),
        Command(("rm", "-rf", "."), "/r/lib", (), None),
    ]


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        pytest.param('grep -E "(MONGO|DB)_URI" .env', [("grep", "-E", "(MONGO|DB)_URI", ".env")], id="quoted-parentheses"),
        pytest.param(
            "find . \\( -name a -o -name b \\) -delete",
            [("find", ".", "(", "-name", "a", "-o", "-name", "b", ")", "-delete")],
            id="escaped-parentheses",
        ),
    ],
)
def test_parentheses_inside_words_stay_in_argv(script: str, expected: list[tuple[str, ...]]) -> None:
    assert argvs(script, "/r") == expected


def test_arithmetic_expansion_keeps_its_echo() -> None:
    assert ("echo", "$((1 + 2))") in argvs("echo $((1 + 2))", "/r")


@pytest.mark.parametrize(
    ("script", "argv"),
    [
        pytest.param("bash -c 'rm -rf src'", RM_SRC, id="bash-c"),
        pytest.param('sh -lc "rm -rf src"', RM_SRC, id="sh-lc"),
        pytest.param('eval "rm -rf src"', RM_SRC, id="eval"),
        pytest.param('echo "$(rm -rf src)"', RM_SRC, id="double-quoted-substitution"),
        pytest.param("x=$(rm -rf src)", RM_SRC, id="assignment-substitution"),
        pytest.param("sudo rm -rf d", RM_D, id="sudo"),
        pytest.param("timeout 5 rm -rf d", RM_D, id="timeout"),
        pytest.param("env X=1 rm -rf d", RM_D, id="env-assignment"),
        pytest.param("/usr/bin/rm -rf d", RM_D, id="absolute-path"),
        pytest.param("ls | xargs rm -rf d", RM_D, id="xargs"),
    ],
)
def test_program_is_reported_with_its_argv(script: str, argv: tuple[str, ...]) -> None:
    assert argv in argvs(script, "/r")


@pytest.mark.parametrize(
    ("script", "argv"),
    [
        pytest.param("P=src; rm -rf $P", RM_SRC, id="assigned-variable"),
        pytest.param("rm -rf $UNSET", ("rm", "-rf", "$UNSET"), id="unknown-variable-kept"),
        pytest.param("D=$(mktemp -d); rm -rf $D/x", ("rm", "-rf", "/tmp/mktemp/x"), id="mktemp-variable"),
        pytest.param("rm -rf ~/p", ("rm", "-rf", "/home/u/p"), id="tilde"),
        pytest.param("rm -rf $HOME/p", ("rm", "-rf", "/home/u/p"), id="home-variable"),
        pytest.param("rm -rf $TMPDIR/p", ("rm", "-rf", "/tmp/p"), id="tmpdir-variable"),
    ],
)
def test_words_are_expanded(monkeypatch: pytest.MonkeyPatch, script: str, argv: tuple[str, ...]) -> None:
    monkeypatch.setenv("HOME", "/home/u")
    assert argv in argvs(script, "/r")


def test_shell_heredoc_is_analysed() -> None:
    assert ("git", "reset", "--hard") in argvs("bash <<'EOF'\ngit reset --hard\nEOF", "/r")


def test_interpreter_heredoc_becomes_code() -> None:
    script = "python3 - <<'EOF'\nprint(open('.env').read())\nEOF"
    assert Command(("python3",), "/r", (), "print(open('.env').read())") in commands(script, "/r")


@pytest.mark.parametrize(
    ("script", "argv"),
    [
        pytest.param('python -c "print(1)"', ("python", "-c", "print(1)"), id="python"),
        pytest.param('uv run python -c "print(1)"', ("python", "-c", "print(1)"), id="uv-run"),
    ],
)
def test_interpreter_inline_code_is_kept(script: str, argv: tuple[str, ...]) -> None:
    assert commands(script, "/r") == [Command(argv, "/r", (), "print(1)")]


@pytest.mark.parametrize(
    ("script", "argv", "redirects"),
    [
        pytest.param("cat < .env", ("cat",), (("<", ".env"),), id="input"),
        pytest.param("echo x >> .env", ("echo", "x"), ((">>", ".env"),), id="append"),
    ],
)
def test_redirects_are_kept(script: str, argv: tuple[str, ...], redirects: tuple[tuple[str, str], ...]) -> None:
    assert commands(script, "/r") == [Command(argv, "/r", redirects, None)]


def test_quoted_text_is_one_argument() -> None:
    assert commands("echo 'rm -rf /'", "/r") == [Command(("echo", "rm -rf /"), "/r", (), None)]


def test_unclosed_quote_raises_value_error() -> None:
    with pytest.raises(ValueError):
        commands("cat 'oops", "/r")


def test_five_nested_shells_are_analysed() -> None:
    assert ("rm", "-rf", "src") in argvs(nest("rm -rf src", 5), "/r")


def test_six_nested_shells_raise() -> None:
    with pytest.raises(TooDeep):
        commands(nest("rm -rf src", 6), "/r")


@pytest.mark.parametrize(
    ("script", "argv"),
    [
        pytest.param("echo `rm -rf new.txt`", ("rm", "-rf", "new.txt"), id="unquoted-backticks"),
        pytest.param("x=`git reset --hard`", ("git", "reset", "--hard"), id="assignment-backticks"),
        pytest.param('echo "`rm -rf a`"', ("rm", "-rf", "a"), id="quoted-backticks"),
    ],
)
def test_backtick_substitution_exposes_its_command(script: str, argv: tuple[str, ...]) -> None:
    assert argv in argvs(script, "/r")


@pytest.mark.parametrize(
    "script",
    [
        pytest.param("echo 'a`b'; rm -rf src", id="backtick-inside-single-quotes"),
        pytest.param("echo '`' ; rm -rf src", id="lone-backtick-inside-single-quotes"),
        pytest.param("echo \\`x; rm -rf src", id="escaped-backtick"),
    ],
)
def test_inert_backtick_does_not_hide_following_command(script: str) -> None:
    assert ("rm", "-rf", "src") in argvs(script, "/r")


def test_unterminated_backtick_is_rejected() -> None:
    with pytest.raises(ValueError, match="unterminated backtick"):
        commands("echo `x; rm -rf src", "/r")


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("git commit -m 'use `rm -rf` carefully'", id="single-quoted-backticks"),
        pytest.param("echo 'a`b'", id="lone-quoted-backtick"),
    ],
)
def test_single_quoted_backticks_run_nothing(command: str) -> None:
    assert [found.argv[0] for found in commands(command, "/r")] == [command.split()[0]]
