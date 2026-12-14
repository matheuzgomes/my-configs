"""What destructive commands would lose, checked against real git repositories."""

import subprocess
from pathlib import Path

import pytest
from guardlib import damage, paths
from guardlib.rules import Finding, Operation


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("build_out/\n.env\n")
    (root / "tracked.txt").write_text("v1\n")
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("a\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


def commit_file(repo: Path, name: str) -> None:
    (repo / name).write_text("x\n")
    git(repo, "add", name)
    git(repo, "commit", "-qm", name)


def origin_repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    repo = make_repo(tmp_path / "repo")
    git(repo, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-qb", "feat")
    return repo


def make_finding(
    operation: Operation, cwd: str = "", targets: tuple[str, ...] = (), detail: str = "detail"
) -> Finding:
    return Finding("destructive", operation, targets, cwd, detail)


@pytest.fixture(autouse=True)
def no_temp_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "TEMP_ROOTS", ("/nonexistent-root/",))


@pytest.mark.parametrize(
    "targets",
    [
        pytest.param(("/nonexistent-root/scratch",), id="temp-root"),
        pytest.param(("node_modules",), id="node-modules"),
        pytest.param((".venv-3.12",), id="venv-3.12"),
    ],
)
def test_temp_or_disposable_removal_loses_nothing(targets: tuple[str, ...]) -> None:
    assert damage.lost(make_finding("rm", "/", targets)) == ()


def test_untracked_directory_lists_its_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "scratch").mkdir()
    (repo / "scratch" / "notes.txt").write_text("n\n")
    finding = make_finding("rm", str(repo), (str(repo / "scratch"),))
    assert damage.lost(finding) == ("scratch/notes.txt",)


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        pytest.param(
            6,
            ("many/f0.txt", "many/f1.txt", "many/f2.txt", "many/f3.txt", "many/f4.txt", "many/f5.txt"),
            id="six-listed",
        ),
        pytest.param(
            8,
            ("many/f0.txt", "many/f1.txt", "many/f2.txt", "many/f3.txt", "many/f4.txt", "3 more"),
            id="eight-capped-with-count",
        ),
    ],
)
def test_untracked_listing_past_the_limit_says_how_many_more(tmp_path: Path, count: int, expected: tuple[str, ...]) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "many").mkdir()
    for index in range(count):
        (repo / "many" / f"f{index}.txt").write_text("n\n")
    finding = make_finding("rm", str(repo), (str(repo / "many"),))
    assert damage.lost(finding) == expected


def test_tracked_clean_directory_loses_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    assert damage.lost(make_finding("rm", str(repo), (str(repo / "src"),))) == ()


def test_tracked_modified_file_is_listed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "tracked.txt").write_text("changed\n")
    finding = make_finding("rm", str(repo), (str(repo / "tracked.txt"),))
    assert damage.lost(finding) == ("tracked.txt",)


def test_glob_expansion_finds_modified_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "tracked.txt").write_text("changed\n")
    assert damage.lost(make_finding("rm", str(repo), ("tracked*",))) == ("tracked.txt",)


def test_git_ignored_build_directory_loses_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "build_out").mkdir()
    (repo / "build_out" / "x.o").write_text("o\n")
    finding = make_finding("rm", str(repo), (str(repo / "build_out"),))
    assert damage.lost(finding) == ()


def test_git_ignored_env_file_is_lost(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / ".env").write_text("KEY=1\n")
    finding = make_finding("rm", str(repo), (str(repo / ".env"),))
    assert damage.lost(finding) == (".env",)


def test_path_outside_any_repo_is_lost(tmp_path: Path) -> None:
    loose = tmp_path / "loose"
    loose.mkdir()
    (loose / "f.txt").write_text("f\n")
    assert damage.lost(make_finding("rm", str(tmp_path), (str(loose),))) == (str(loose),)


def test_variable_target_is_returned_as_is() -> None:
    assert damage.lost(make_finding("rm", "/", ("$X/a",))) == ("$X/a",)


def test_git_directory_is_lost(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    finding = make_finding("rm", str(repo), (str(repo / ".git"),))
    assert damage.lost(finding) == (str(repo / ".git"),)


@pytest.mark.parametrize(
    ("targets", "cwd"),
    [
        pytest.param((), "/", id="no-targets"),
        pytest.param(("scratch",), "", id="relative-without-cwd"),
    ],
)
def test_unknown_removal_targets(targets: tuple[str, ...], cwd: str) -> None:
    assert damage.lost(make_finding("rm", cwd, targets)) == (damage.UNKNOWN,)


def test_reset_hard_on_clean_repo_loses_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    assert damage.lost(make_finding("reset-hard", str(repo))) == ()


def test_reset_hard_lists_modified_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "tracked.txt").write_text("changed\n")
    assert damage.lost(make_finding("reset-hard", str(repo))) == ("tracked.txt",)


def test_clean_lists_untracked_file_despite_force_flags(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    (repo / "junk.txt").write_text("j\n")
    finding = make_finding("clean", str(repo), ("-fdx",))
    assert damage.lost(finding) == ("junk.txt",)


def test_clean_without_untracked_files_loses_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    assert damage.lost(make_finding("clean", str(repo), ("-fdx",))) == ()


def test_push_lease_without_operands_to_default_branch_is_not_lost(tmp_path: Path) -> None:
    repo = origin_repo(tmp_path)
    assert damage.lost(make_finding("push-lease", str(repo))) == ()


def test_push_lease_to_main_is_lost(tmp_path: Path) -> None:
    repo = origin_repo(tmp_path)
    finding = make_finding("push-lease", str(repo), ("origin", "main"))
    assert damage.lost(finding) == ("main",)


def test_push_lease_without_origin(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "plain")
    finding = make_finding("push-lease", str(repo), ("origin", "main"))
    assert damage.lost(finding) == ("no origin",)


def test_branch_delete_of_local_only_branch_is_lost(tmp_path: Path) -> None:
    repo = origin_repo(tmp_path)
    git(repo, "checkout", "-qb", "local-only")
    commit_file(repo, "only.txt")
    assert damage.lost(make_finding("branch-delete", str(repo), ("local-only",))) == (
        "local-only",
    )


def test_branch_delete_of_pushed_branch_loses_nothing(tmp_path: Path) -> None:
    repo = origin_repo(tmp_path)
    git(repo, "checkout", "-qb", "shipped")
    commit_file(repo, "shipped.txt")
    git(repo, "push", "-q", "origin", "shipped")
    assert damage.lost(make_finding("branch-delete", str(repo), ("shipped",))) == ()


def test_push_force_loses_remote_history() -> None:
    assert damage.lost(make_finding("push-force")) == ("remote history",)


@pytest.mark.parametrize(
    ("operation", "detail"),
    [
        pytest.param("stash-drop", "git stash drop", id="stash-drop"),
        pytest.param("device", "dd writes a device", id="device"),
        pytest.param("unparsed", "unparsed command", id="unparsed"),
    ],
)
def test_opaque_operations_report_their_detail(operation: Operation, detail: str) -> None:
    assert damage.lost(make_finding(operation, detail=detail)) == (detail,)


def test_missing_git_is_unknown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert damage.lost(make_finding("reset-hard", str(tmp_path))) == (damage.UNKNOWN,)


def reset_finding(cwd: str) -> Finding:
    return Finding("destructive", "reset-hard", (), cwd, "")


def test_reset_in_missing_temp_cwd_runs_no_git() -> None:
    assert damage.lost(reset_finding("/tmp/s/scratchpad/clone")) == ()


def test_reset_in_non_repo_cwd_is_unknown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "TEMP_ROOTS", ("/nonexistent-root/",))
    assert damage.lost(reset_finding(str(tmp_path))) == ("unknown",)


def test_rm_lists_untracked_file_with_brackets(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "a[1]").write_text("x\n")
    finding = Finding("destructive", "rm", ("a[1]",), str(tmp_path), "")
    assert any(loss.endswith("a[1]") for loss in damage.lost(finding))
