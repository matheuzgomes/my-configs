"""Split one Bash command into the simple commands it would run."""

import os
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, replace

from guardlib.paths import MKTEMP

MAX_DEPTH: int = 5
PUNCTUATION: str = ";&|<>\n"
SEPARATORS: frozenset[str] = frozenset({";", "&", "&&", "||", "|", "|&", "\n", ";;", "{", "}"})
WRAPPERS: frozenset[str] = frozenset(
    {"sudo", "env", "time", "command", "exec", "nice", "nohup", "timeout", "builtin", "then", "do", "else", "!", "{", "if", "while", "until", "elif"}
)
OPTION_WRAPPERS: frozenset[str] = frozenset({"sudo", "env", "nice", "timeout"})
XARGS_VALUE_FLAGS: frozenset[str] = frozenset({"-I", "-n", "-P", "-d", "-L", "-s", "-E"})
UV_VALUE_FLAGS: frozenset[str] = frozenset({"--python", "--with", "-p", "--directory", "--project"})
SHELLS: frozenset[str] = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
CHANGE_DIR: frozenset[str] = frozenset({"cd", "pushd"})
DECLARATIONS: frozenset[str] = frozenset({"export", "local", "declare", "readonly"})
INTERPRETER_FLAGS: frozenset[str] = frozenset({"-c", "-e"})
INTERPRETERS: re.Pattern[str] = re.compile(r"^(?:python[\d.]*|node|ruby|perl|php|deno|bun)$")
SHELL_FLAG: re.Pattern[str] = re.compile(r"^-\w*c\w*$")
HEREDOC: re.Pattern[str] = re.compile(r"<<-?\s*(['\"]?)([\w.-]+)\1")
HEAD_SPLIT: re.Pattern[str] = re.compile(r"\|\||&&|[|;&]")
ASSIGN: re.Pattern[str] = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.DOTALL)
ASSIGN_PREFIX: re.Pattern[str] = re.compile(r"^[A-Za-z_]\w*=")
LEADING_DIGIT: re.Pattern[str] = re.compile(r"^\d")
REDIRECT: re.Pattern[str] = re.compile(r"[<>&|]*[<>][<>&|]*")
VARIABLE: re.Pattern[str] = re.compile(r"\$\{(\w+)\}|\$(\w+)")
MKTEMP_CALL: re.Pattern[str] = re.compile(r"\$\(\s*mktemp")

_Segment = tuple[list[str], list[tuple[str, str]]]


@dataclass(frozen=True)
class Command:
    """One simple command: its expanded argv, working directory, redirections and interpreter code."""

    argv: tuple[str, ...]
    cwd: str
    redirects: tuple[tuple[str, str], ...]
    code: str | None


class TooDeep(Exception):
    """Raised when commands nest deeper than MAX_DEPTH."""


@dataclass
class _State:
    cwd: str
    env: dict[str, str]


def commands(command: str, cwd: str) -> list[Command]:
    """Return the simple commands that command runs, starting in cwd ("" when unknown)."""
    return _analyze(command, _State(cwd=cwd, env={}), 0)


def _analyze(command: str, state: _State, depth: int) -> list[Command]:
    if depth > MAX_DEPTH:
        raise TooDeep(f"commands nest deeper than {MAX_DEPTH} levels")
    local: _State = replace(state, env=dict(state.env))
    script, bodies = _heredocs(command)
    found: list[Command] = []
    for head, body in bodies:
        found += _heredoc(head, body, local, depth)
    for words, redirects in _segments(_tokens(script)):
        found += _segment(words, redirects, local, depth)
    return found


def _tokens(script: str) -> list[str]:
    lexer = shlex.shlex(_open_subshells(_backticks(script.replace("\\\n", " "))), posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    tokens: list[str] = []
    for token in lexer:
        if tokens and _unclosed(tokens[-1]):
            tokens[-1] = f"{tokens[-1]} {token}"
        else:
            tokens.append(token)
    return tokens


def _unclosed(token: str) -> bool:
    return "$(" in token and token.count("(") > token.count(")")


_Scan = tuple[str, bool, bool]


def _backticks(script: str) -> str:
    out: list[str] = []
    state: _Scan = ("", False, False)
    for char in script:
        text, state = _backtick_step(char, state)
        out.append(text)
    if state[1]:
        raise ValueError("unterminated backtick")
    return "".join(out)


def _backtick_step(char: str, state: _Scan) -> tuple[str, _Scan]:
    quote, substitution, escaped = state
    if escaped:
        return char, (quote, substitution, False)
    if char == "\\" and quote != "'":
        return char, (quote, substitution, True)
    if char == "`" and quote != "'":
        return ("$(" if not substitution else ")"), (quote, not substitution, False)
    return char, (_quote_state(quote, char), substitution, False)


def _open_subshells(script: str) -> str:
    out: list[str] = []
    quote: str = ""
    depth: int = 0
    for index, char in enumerate(script):
        quote = _quote_state(quote, char)
        if quote or char not in "()":
            out.append(char)
            continue
        depth, kept = _paren(char, depth, script[index - 1 : index])
        out.append(char if kept else "\n")
    return "".join(out)


def _quote_state(quote: str, char: str) -> str:
    if quote:
        return "" if char == quote else quote
    return char if char in "'\"" else ""


def _paren(char: str, depth: int, previous: str) -> tuple[int, bool]:
    if previous == "\\":
        return depth, True
    if char == "(":
        return (depth + 1, True) if depth or previous == "$" else (0, False)
    return (depth - 1, True) if depth else (0, False)


def _segments(tokens: list[str]) -> list[_Segment]:
    done: list[_Segment] = []
    words: list[str] = []
    redirects: list[tuple[str, str]] = []
    operator: str = ""
    for token in tokens:
        if operator:
            redirects.append((operator, token))
            operator = ""
        elif token in SEPARATORS:
            done.append((words, redirects))
            words, redirects = [], []
        elif REDIRECT.fullmatch(token):
            operator = token
        else:
            words.append(token)
    done.append((words, redirects))
    return [segment for segment in done if segment[0] or segment[1]]


def _heredocs(command: str) -> tuple[str, list[tuple[list[str], str]]]:
    lines = command.split("\n")
    kept: list[str] = []
    bodies: list[tuple[list[str], str]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        match = HEREDOC.search(line)
        if match and not line.lstrip().startswith("#"):
            body, index = _heredoc_body(lines, index + 1, match.group(2))
            bodies.append((_head_words(line[: match.start()]), body))
        index += 1
    return "\n".join(kept), bodies


def _heredoc_body(lines: list[str], start: int, delimiter: str) -> tuple[str, int]:
    end = start
    while end < len(lines) and lines[end].strip() != delimiter:
        end += 1
    return "\n".join(lines[start:end]), end


def _head_words(head: str) -> list[str]:
    return HEAD_SPLIT.split(head)[-1].split()


def _heredoc(head: list[str], body: str, state: _State, depth: int) -> list[Command]:
    argv = strip_wrappers(head)
    if not argv:
        return []
    if argv[0] in SHELLS:
        return _analyze(body, state, depth + 1)
    if INTERPRETERS.match(argv[0]):
        return [Command((argv[0],), state.cwd, (), body)]
    return []


def _segment(words: list[str], redirects: list[tuple[str, str]], state: _State, depth: int) -> list[Command]:
    found = _substitution_commands(words, state, depth)
    if _bookkeeping(words, state):
        return found
    argv = strip_wrappers(words)
    if argv and argv[0] in CHANGE_DIR:
        _change_dir(argv, state)
        return found
    argv = _uv_inner(argv)
    nested = _nested(argv, state, depth)
    if nested is not None:
        return found + nested
    return found + [_simple(argv, redirects, state)]


def _substitution_commands(words: list[str], state: _State, depth: int) -> list[Command]:
    found: list[Command] = []
    for word in words:
        for code in _dollar_paren(word):
            found += _analyze(code, state, depth + 1)
    return found


def _dollar_paren(word: str) -> list[str]:
    found: list[str] = []
    start = word.find("$(")
    while start != -1:
        end = _closing(word, start + 1)
        found.append(word[start + 2 : end])
        start = word.find("$(", end)
    return found


def _closing(word: str, open_at: int) -> int:
    depth = 0
    for index in range(open_at, len(word)):
        if word[index] == "(":
            depth += 1
        elif word[index] == ")":
            depth -= 1
            if depth == 0:
                return index
    return len(word)


def _bookkeeping(words: list[str], state: _State) -> bool:
    if words and all(ASSIGN.match(word) for word in words):
        for word in words:
            _assign(word, state)
        return True
    if words and words[0] in DECLARATIONS:
        for word in words[1:]:
            _assign(word, state)
        return True
    return False


def _assign(word: str, state: _State) -> None:
    match: re.Match[str] | None = ASSIGN.match(word)
    if match is not None:
        state.env[match.group(1)] = _value(match.group(2), state)


def _value(text: str, state: _State) -> str:
    if MKTEMP_CALL.search(text):
        return MKTEMP
    expanded = expand(text, state)
    return "" if expanded is None else expanded


def _change_dir(argv: list[str], state: _State) -> None:
    target = expand(argv[1] if len(argv) > 1 else "~", state)
    state.cwd = "" if target is None else os.path.normpath(os.path.join(state.cwd, target))


def _nested(argv: list[str], state: _State, depth: int) -> list[Command] | None:
    if not argv:
        return None
    code = _shell_code(argv)
    if code is not None:
        return _analyze(code, state, depth + 1)
    if argv[0] == "eval":
        return _analyze(" ".join(argv[1:]), state, depth + 1)
    return None


def _shell_code(argv: list[str]) -> str | None:
    if argv[0] not in SHELLS:
        return None
    return _code_after(argv, lambda word: SHELL_FLAG.match(word) is not None)


def _interpreter_code(argv: list[str]) -> str | None:
    if not argv or not INTERPRETERS.match(argv[0]):
        return None
    return _code_after(argv, lambda word: word in INTERPRETER_FLAGS)


def _code_after(argv: list[str], is_flag: Callable[[str], bool]) -> str | None:
    return next((argv[index + 1] for index in range(1, len(argv) - 1) if is_flag(argv[index])), None)


def _simple(argv: list[str], redirects: list[tuple[str, str]], state: _State) -> Command:
    values = [_expanded(word, state) for word in argv]
    return Command(
        argv=tuple(values),
        cwd=state.cwd,
        redirects=tuple((operator, _expanded(target, state)) for operator, target in redirects),
        code=_interpreter_code(values),
    )


def _expanded(word: str, state: _State) -> str:
    value = expand(word, state)
    return word if value is None else value


def _uv_inner(argv: list[str]) -> list[str]:
    if not argv or argv[0] != "uv" or "run" not in argv:
        return argv
    index = argv.index("run") + 1
    while index < len(argv) and argv[index].startswith("-"):
        index += 2 if argv[index] in UV_VALUE_FLAGS else 1
    return argv[index:]


def expand(word: str, state: _State) -> str | None:
    """Expand ~ and $NAME in word, or return None when a variable is unknown."""
    home = os.path.expanduser("~")
    text = home + word[1:] if word.startswith("~") else word

    def replace_variable(match: re.Match[str]) -> str:
        return _lookup(match.group(1) or match.group(2), state, home)

    try:
        return VARIABLE.sub(replace_variable, text)
    except KeyError:
        return None


def _lookup(name: str, state: _State, home: str) -> str:
    if name == "HOME":
        return home
    if name == "TMPDIR":
        return os.path.dirname(MKTEMP)
    return state.env[name]


def strip_wrappers(argv: list[str]) -> list[str]:
    """Drop leading assignments, wrapper commands and xargs options, then keep the program's basename."""
    index = 0
    while index < len(argv):
        word = argv[index]
        if ASSIGN_PREFIX.match(word):
            index += 1
        elif word in WRAPPERS:
            index = _skip_options(argv, index + 1, word)
        else:
            break
    rest = _drop_xargs(argv[index:])
    return [os.path.basename(rest[0]), *rest[1:]] if rest else rest


def _skip_options(argv: list[str], start: int, name: str) -> int:
    index = start
    if name in OPTION_WRAPPERS:
        while index < len(argv) and _is_option_arg(argv[index], name):
            index += 1
    return index


def _is_option_arg(word: str, name: str) -> bool:
    if name == "timeout" and LEADING_DIGIT.match(word):
        return True
    return word.startswith("-") or ASSIGN_PREFIX.match(word) is not None


def _drop_xargs(argv: list[str]) -> list[str]:
    if not argv or argv[0] != "xargs":
        return argv
    index = 1
    while index < len(argv) and argv[index].startswith("-"):
        index += 2 if argv[index] in XARGS_VALUE_FLAGS else 1
    return argv[index:]
