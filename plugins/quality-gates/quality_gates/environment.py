"""The environment and working directory of the hook event being answered, kept per thread and per block."""

import contextvars
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

_ENV: contextvars.ContextVar[Mapping[str, str] | None] = contextvars.ContextVar("env", default=None)
_CWD: contextvars.ContextVar[str | None] = contextvars.ContextVar("cwd", default=None)


@contextmanager
def use(env: Mapping[str, str], cwd: str) -> Iterator[None]:
    """Run the block with `env` and `cwd` as the event's environment and working directory, then restore the previous ones."""
    env_token: contextvars.Token[Mapping[str, str] | None] = _ENV.set(dict(env))
    cwd_token: contextvars.Token[str | None] = _CWD.set(cwd)
    try:
        yield
    finally:
        _ENV.reset(env_token)
        _CWD.reset(cwd_token)


def get(name: str, default: str | None = None) -> str | None:
    """The variable from the active environment of `use`, else from the process environment."""
    env = _ENV.get()
    source: Mapping[str, str] = os.environ if env is None else env
    return source.get(name, default)


def snapshot() -> dict[str, str]:
    """A new dict copy of the active environment of `use`, else of the process environment."""
    env = _ENV.get()
    source: Mapping[str, str] = os.environ if env is None else env
    return dict(source)


def cwd(payload: dict[str, object]) -> Path:
    """The payload's non-empty "cwd", else the working directory of the active `use`, else the process working directory."""
    given = payload.get("cwd")
    if isinstance(given, str) and given:
        return Path(given)
    active: str | None = _CWD.get()
    return Path(os.getcwd()) if active is None else Path(active)
