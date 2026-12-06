import importlib.metadata
import os
from pathlib import Path

import pytest

from quality_gates import tools
from tests import conftest
from tests.conftest import SHARED_CACHES, share_caches


def test_without_uv_on_the_path_the_caches_stay_unset_and_nothing_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SHARED_CACHES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", "")
    share_caches()
    assert [name for name in SHARED_CACHES if name in os.environ] == []


def test_each_test_gets_a_fresh_empty_home(home: Path) -> None:
    assert (Path.home(), list(home.iterdir())) == (home, [])


def test_mutmut_extras_is_empty_when_mutmut_is_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert conftest.mutmut_extras() == ()


def test_mutmut_extras_pins_the_installed_mutmut_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "3.10.0")
    assert conftest.mutmut_extras() == ("--with", "mutmut==3.10.0")


def test_dryer_runs_with_the_mutmut_pin_of_this_environment() -> None:
    assert conftest.mutmut_extras() == tools.DRYER_WITH
