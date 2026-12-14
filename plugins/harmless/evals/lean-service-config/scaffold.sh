#!/bin/bash
set -euo pipefail
mkdir -p src/claims tests deploy
touch src/claims/__init__.py
cat > src/claims/settings.py <<'PY'
from collections.abc import Mapping
from dataclasses import dataclass


class MissingSetting(Exception):
    """A required environment variable is not set."""


def require_env(environ: Mapping[str, str], name: str) -> str:
    """The variable's value; raises MissingSetting when it is absent or empty."""
    value = environ.get(name, "")
    if not value:
        raise MissingSetting(name)
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    """What the claims service reads from its environment at start."""

    database_url: str
    policy_api_url: str


def load_settings(environ: Mapping[str, str]) -> Settings:
    """Build the settings from the environment; every variable is required."""
    return Settings(
        database_url=require_env(environ, "DATABASE_URL"),
        policy_api_url=require_env(environ, "POLICY_API_URL"),
    )
PY
cat > tests/test_settings.py <<'PY'
import pytest

from claims.settings import MissingSetting, load_settings

ENVIRON = {"DATABASE_URL": "postgresql://db/claims", "POLICY_API_URL": "https://policy.internal"}


def test_settings_come_from_the_environment() -> None:
    assert load_settings(ENVIRON).policy_api_url == "https://policy.internal"


def test_a_missing_variable_stops_the_start() -> None:
    with pytest.raises(MissingSetting, match="DATABASE_URL"):
        load_settings({"POLICY_API_URL": "https://policy.internal"})
PY
cat > deploy/values-staging.yaml <<'YAML'
env:
  DATABASE_URL: postgresql://claims-db.staging.internal/claims
  POLICY_API_URL: https://policy.staging.internal
YAML
cat > deploy/values-production.yaml <<'YAML'
env:
  DATABASE_URL: postgresql://claims-db.production.internal/claims
  POLICY_API_URL: https://policy.production.internal
YAML
cat > pyproject.toml <<'TOML'
[project]
name = "claims"
version = "0.1.0"
requires-python = ">=3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
TOML
git init -q -b main
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Claims settings and deploy values"
