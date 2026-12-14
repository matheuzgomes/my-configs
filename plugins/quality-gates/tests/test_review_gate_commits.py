import json
import subprocess
from pathlib import Path

import pytest

from quality_gates import review_gate
from test_hooks import CLEAN, edit
from test_review_gate import REPORT, review, rules, start_agent, stop, two_counted_reviews

pytestmark = pytest.mark.usefixtures("analyzer_memo")

TWENTY_LINES = "".join(f"VALUE_{number} = {number}\n" for number in range(20))
TWENTY_ONE_LINES = TWENTY_LINES + "VALUE_20 = 20\n"


@pytest.fixture(autouse=True)
def review_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUALITY_GATES_REVIEW", "on")


@pytest.fixture
def transcript(tmp_path: Path) -> Path:
    path = tmp_path / "main.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n", encoding="utf-8")
    return path


def commit(repository: Path) -> None:
    subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"], check=True)


def change_after_two_reviews_and_a_commit(repository: Path, transcript: Path) -> None:
    two_counted_reviews(repository, transcript)
    commit(repository)
    edit(repository / "src" / "m.py", CLEAN + "\n\nVALUE = 1\n", CLEAN + "\n\nVALUE = 2\n")


def test_a_change_after_a_commit_owes_a_review_again(repository: Path, transcript: Path):
    change_after_two_reviews_and_a_commit(repository, transcript)
    assert rules(stop(transcript)) == ["design-review"]


def test_the_reviewer_may_start_again_after_a_commit(repository: Path, transcript: Path):
    change_after_two_reviews_and_a_commit(repository, transcript)
    assert start_agent("quality-gates:design-reviewer") is None


def test_the_first_review_after_a_commit_counts_one_round(repository: Path, transcript: Path, plugin_data: Path):
    change_after_two_reviews_and_a_commit(repository, transcript)
    review(transcript, REPORT)
    record = json.loads((plugin_data / "sessions" / "s1.json").read_text(encoding="utf-8"))
    assert record["review"]["rounds"] == 1


def written(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    ("folder", "name", "text", "owed"),
    [
        pytest.param("tests", "test_m.py", TWENTY_LINES, [], id="twenty-test-lines-owe-none"),
        pytest.param("tests", "test_m.py", TWENTY_ONE_LINES, ["design-review"], id="twenty-one-test-lines-owe-one"),
        pytest.param("src", "m.py", "VALUE = 1\n", ["design-review"], id="one-source-line-owes-one"),
    ],
)
def test_only_a_small_change_to_test_files_skips_the_review(tmp_path: Path, folder: str, name: str, text: str, owed: list[str]):
    path = written(tmp_path / folder / name, text)
    assert [violation.rule for violation in review_gate.owed({path: ""}, {}, {})] == owed


@pytest.mark.parametrize(
    ("kept", "owed"),
    [pytest.param(0, ["design-review"], id="twenty-one-deleted-test-lines-owe-one"), pytest.param(1, [], id="twenty-deleted-test-lines-owe-none")],
)
def test_deleted_test_lines_count_toward_the_small_change(tmp_path: Path, kept: int, owed: list[str]):
    path = written(tmp_path / "tests" / "test_m.py", TWENTY_ONE_LINES.splitlines(keepends=True)[0] * kept)
    assert [violation.rule for violation in review_gate.owed({path: TWENTY_ONE_LINES}, {}, {})] == owed


def test_a_small_test_change_beside_a_source_change_owes_a_review_of_both(tmp_path: Path):
    test = written(tmp_path / "tests" / "test_m.py", "VALUE = 1\n")
    source = written(tmp_path / "src" / "m.py", "VALUE = 1\n")
    assert sorted(violation.path for violation in review_gate.owed({test: "", source: ""}, {}, {})) == sorted([test, source])
