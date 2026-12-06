from pathlib import Path

import pytest

from quality_gates.config_files import Kind, _read_pre_commit, kind, settings


@pytest.mark.parametrize(
    ("folders", "expected"),
    [
        ((".claude",), Kind.SETTINGS),
        ((), None),
    ],
)
def test_a_settings_file_is_watched_only_inside_the_claude_folder(
    tmp_path: Path, folders: tuple[str, ...], expected: Kind | None
) -> None:
    assert kind(tmp_path.joinpath(*folders, "settings.json")) is expected


@pytest.mark.parametrize(
    "relative",
    [
        (".github", "workflows", "ci.yml"),
        (".github", "workflows", "ci.yaml"),
        (".circleci", "config.yml"),
    ],
)
def test_a_workflow_file_in_the_ci_folders_is_watched_as_ci(tmp_path: Path, relative: tuple[str, ...]) -> None:
    assert kind(tmp_path.joinpath(*relative)) is Kind.CI


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"name": "svc"}', {"name": "svc"}),
        ('[{"id": "a"}]', {".a.@": True, ".a.id": "a"}),
    ],
)
def test_a_json_file_without_a_known_prefix_keeps_its_keys_unprefixed(text: str, expected: dict[str, object]) -> None:
    assert settings(Kind.JSON, Path("package.json"), text) == expected


def test_a_duplicate_ini_option_keeps_the_last_value() -> None:
    text = "[flake8]\nmax-line-length = 100\nmax-line-length = 120\n"
    assert settings(Kind.INI, Path("setup.cfg"), text) == {"tool.flake8.max-line-length": "120"}


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        pytest.param(
            Path("setup.cfg"),
            "[flake8]\nformat = 50%%\n",
            {"tool.flake8.format": "50%%"},
            id="test_a_percent_sign_in_an_ini_value_is_kept_as_written",
        ),
        pytest.param(
            Path(".coveragerc"),
            "[report]\nfail_under = 100\n",
            {"tool.coverage.report.fail_under": "100"},
            id="test_a_coveragerc_section_is_read_as_a_coverage_table",
        ),
    ],
)
def test_an_ini_value_is_read_as_its_file_section_defines_it(
    path: Path, text: str, expected: dict[str, str]
) -> None:
    assert settings(Kind.INI, path, text) == expected


def test_an_importlinter_contract_section_is_marked_present() -> None:
    text = "[importlinter:contract:layers]\ntype = layers\n"
    assert settings(Kind.INI, Path("setup.cfg"), text) == {
        "tool.importlinter.contracts.layers.@": True,
        "tool.importlinter.contracts.layers.type": "layers",
    }


def test_a_pre_commit_file_with_only_comments_reads_as_empty() -> None:
    assert _read_pre_commit(Path(".pre-commit-config.yaml"), "# only a comment\n") == {"precommit": {}}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        pytest.param(
            "- a\n",
            "list",
            id="test_a_pre_commit_file_that_is_not_a_mapping_names_its_type",
        ),
        pytest.param(
            "a: [",
            "while parsing a flow node\n"
            "expected the node content, but found '<stream end>'\n"
            '  in "<unicode string>", line 1, column 5:\n'
            "    a: [\n"
            "        ^",
            id="test_a_pre_commit_file_that_does_not_parse_reports_the_yaml_error",
        ),
    ],
)
def test_a_pre_commit_file_that_is_not_a_valid_mapping_raises_its_message(text: str, message: str) -> None:
    with pytest.raises(ValueError) as caught:
        _read_pre_commit(Path(".pre-commit-config.yaml"), text)
    assert str(caught.value) == message
