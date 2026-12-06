from pathlib import Path

import pytest

from quality_gates import environment
from quality_gates.config_files import Kind, kind
from quality_gates.config_guard import Permission, proposed_text, review

PYPROJECT = """[project]
name = "svc"
dependencies = ["fastapi"]

[tool.ruff.lint]
select = ["F", "B"]
ignore = ["B008"]

[tool.ruff.lint.pylint]
max-args = 5

[tool.coverage.report]
fail_under = 100

[[tool.mypy.overrides]]
module = "legacy.*"
disallow_untyped_defs = true
"""
PRE_COMMIT = """repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.17.0
    hooks:
      - id: ruff
      - id: ruff-format
"""


def ruling(path: Path, before: str | None, after: str) -> Permission | None:
    if before is not None:
        path.write_text(before, encoding="utf-8")
    found = review(path, before, after)
    return found.permission if found else None


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ('ignore = ["B008"]', 'ignore = ["B008", "S101"]', Permission.DENY),
        ('select = ["F", "B"]', 'select = ["F"]', Permission.DENY),
        ('select = ["F", "B"]', 'select = ["F", "B", "S"]', None),
        ("max-args = 5", "max-args = 7", Permission.DENY),
        ("max-args = 5", "max-args = 4", None),
        ("fail_under = 100", "fail_under = 95", Permission.DENY),
        ("disallow_untyped_defs = true", "disallow_untyped_defs = false", Permission.DENY),
        ('dependencies = ["fastapi"]', 'dependencies = ["fastapi", "httpx"]', None),
        ("[tool.coverage.report]", "[tool.bandit]\nskips = []\n\n[tool.coverage.report]", Permission.ASK),
        ("fail_under = 100", "fail_under = ", Permission.ASK),
    ],
)
def test_pyproject_changes(tmp_path: Path, old: str, new: str, expected: Permission | None):
    assert ruling(tmp_path / "pyproject.toml", PYPROJECT, PYPROJECT.replace(old, new)) == expected


def test_a_legacy_top_level_ruff_key_counts_as_lint(tmp_path: Path):
    before = '[tool.ruff]\nignore = ["E501"]\n'
    assert ruling(tmp_path / "pyproject.toml", before, before.replace('"E501"', '"E501", "F401"')) == Permission.DENY


def test_a_mypy_override_that_ignores_errors_is_denied(tmp_path: Path):
    after = PYPROJECT + '\n[[tool.mypy.overrides]]\nmodule = "new.*"\nignore_errors = true\n'
    assert ruling(tmp_path / "pyproject.toml", PYPROJECT, after) == Permission.DENY


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (PRE_COMMIT.replace("      - id: ruff-format\n", ""), Permission.DENY),
        (PRE_COMMIT + "      - id: ruff-check\n", None),
        (PRE_COMMIT.replace("v0.17.0", "v0.17.6"), None),
        (PRE_COMMIT.replace("      - id: ruff\n", "      - id: ruff\n        exclude: ^legacy/\n"), Permission.ASK),
    ],
)
def test_pre_commit_changes(tmp_path: Path, after: str, expected: Permission | None):
    assert ruling(tmp_path / ".pre-commit-config.yaml", PRE_COMMIT, after) == expected


def test_ini_files_map_to_the_same_tool_keys(tmp_path: Path):
    before = "[mypy]\nstrict = True\n\n[coverage:report]\nomit =\n    a.py\n"
    assert ruling(tmp_path / "setup.cfg", before, before.replace("strict = True", "strict = False")) == Permission.DENY
    assert ruling(tmp_path / "setup.cfg", before, before + "    b.py\n") == Permission.DENY


def test_an_import_linter_contract_cannot_go(tmp_path: Path):
    before = "[importlinter]\nroot_package = svc\n\n[importlinter:contract:layers]\nname = Layers\ntype = layers\n"
    after = "[importlinter]\nroot_package = svc\n"
    assert ruling(tmp_path / ".importlinter", before, after) == Permission.DENY


def test_a_workflow_change_asks(tmp_path: Path):
    workflow = tmp_path / ".github" / "workflows" / "qa.yml"
    workflow.parent.mkdir(parents=True)
    assert ruling(workflow, "on: push\n", "on: pull_request\n") == Permission.ASK


def test_a_new_config_file_that_ignores_rules_asks_instead_of_denying(tmp_path: Path):
    assert ruling(tmp_path / "ruff.toml", None, '[lint]\nignore = ["E501"]\n') == Permission.ASK


def test_unparseable_config_asks(tmp_path: Path):
    assert ruling(tmp_path / "pyproject.toml", PYPROJECT, PYPROJECT + "[broken\n") == Permission.ASK


def test_disabling_every_hook_is_denied(tmp_path: Path):
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    assert ruling(settings, '{"model": "opus"}', '{"model": "opus", "disableAllHooks": true}') == Permission.DENY
    assert ruling(settings, '{"model": "opus"}', '{"model": "sonnet"}') is None


def test_an_unwatched_file_passes(tmp_path: Path):
    assert ruling(tmp_path / "README.md", "a", "b") is None


def test_the_proposed_text_applies_each_edit_in_order():
    current = "a = 1\nb = 1\n"
    assert proposed_text({"old_string": "1", "new_string": "2"}, current) == "a = 2\nb = 1\n"
    assert proposed_text({"old_string": "1", "new_string": "2", "replace_all": True}, current) == "a = 2\nb = 2\n"
    assert proposed_text({"edits": [{"old_string": "a", "new_string": "c"}, {"old_string": "c = 1", "new_string": "c = 3"}]}, current) == "c = 3\nb = 1\n"
    assert proposed_text({"old_string": "zzz", "new_string": "y"}, current) is None
    assert proposed_text({"content": "x"}, current) == "x"


def test_a_file_under_the_plugin_root_of_the_event_is_plugin_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    with environment.use({"CLAUDE_PLUGIN_ROOT": str(tmp_path)}, "/"):
        assert kind(tmp_path / "hooks.json") is Kind.PLUGIN


def developed_plugin(base: Path, home: str) -> Path:
    (base / "configs" / ".git").mkdir(parents=True)
    (base / "other" / ".git").mkdir(parents=True)
    plugin = base / home / "qg"
    plugin.mkdir(parents=True)
    return plugin


@pytest.mark.parametrize(
    ("home", "project", "config", "expected"),
    [
        pytest.param("configs/plugins", "configs", "", None, id="project-is-the-plugin-work-tree"),
        pytest.param("configs/plugins", "configs/plugins", "", None, id="project-inside-the-plugin-work-tree"),
        pytest.param("configs/plugins", "other", "", Kind.PLUGIN, id="project-in-another-work-tree"),
        pytest.param("configs/plugins", "configs/notes", "", Kind.PLUGIN, id="project-elsewhere-in-the-plugin-work-tree"),
        pytest.param("configs/plugins", "", "", Kind.PLUGIN, id="no-project"),
        pytest.param("cache", "cache", "", Kind.PLUGIN, id="plugin-outside-any-work-tree"),
        pytest.param("configs/.claude/plugins/cache", "configs", "", Kind.PLUGIN, id="installed-copy-under-the-home-claude-folder"),
        pytest.param("configs/custom/plugins/cache", "configs", "configs/custom", Kind.PLUGIN, id="installed-copy-under-the-configured-claude-folder"),
    ],
)
def test_a_plugin_file_is_plugin_kind_unless_the_project_shares_its_work_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, home: str, project: str, config: str, expected: Kind | None
) -> None:
    plugin = developed_plugin(tmp_path, home)
    monkeypatch.setenv("HOME", str(tmp_path / "configs"))
    project_dir = str(tmp_path / project) if project else ""
    configured = {"CLAUDE_CONFIG_DIR": str(tmp_path / config)} if config else {}
    with environment.use({"CLAUDE_PLUGIN_ROOT": str(plugin), "CLAUDE_PROJECT_DIR": project_dir, **configured}, "/"):
        assert kind(plugin / "hooks.json") is expected


def test_inside_the_plugin_work_tree_only_the_general_rules_watch_its_files(tmp_path: Path) -> None:
    plugin = developed_plugin(tmp_path, "configs/plugins")
    loosened = PYPROJECT.replace('select = ["F", "B"]', 'select = ["F"]')
    with environment.use({"CLAUDE_PLUGIN_ROOT": str(plugin), "CLAUDE_PROJECT_DIR": str(tmp_path / "configs")}, "/"):
        ruling = review(plugin / "pyproject.toml", PYPROJECT, loosened)
        assert ruling is not None
        assert ruling.permission is Permission.DENY
        assert review(plugin / "tests" / "test_x.py", "A = 1\n", "A = 2\n") is None
