import subprocess
from pathlib import Path

from quality_gates import file_gates
from quality_gates.moves import with_origins

LEGACY = "def total(values):\n    # add them up\n    return sum(values)\n\n\ndef count(values):\n    return len(values)\n"
SPLIT = "def first(values):\n    return values[0]\n\n\ndef last(values):\n    return values[-1]\n\n\n" + LEGACY


def commit(repository: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repository / name).parent.mkdir(parents=True, exist_ok=True)
        (repository / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"], check=True)


def move(repository: Path, source: str, target: str, text: str) -> Path:
    (repository / source).unlink()
    path = repository / target
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_a_moved_file_is_judged_against_the_file_it_left(repository: Path):
    commit(repository, {"src/m.py": LEGACY})
    path = move(repository, "src/m.py", "src/pkg/m.py", LEGACY + "\n\nVALUE = 1\n")
    [(_, original, _)] = with_origins([(path, "", path.read_text())])
    assert original == LEGACY
    assert file_gates.check(path, original, path.read_text()) == []


def test_a_part_split_out_of_a_file_is_judged_against_that_file(repository: Path):
    commit(repository, {"src/m.py": SPLIT})
    path = move(repository, "src/m.py", "src/totals.py", LEGACY)
    assert with_origins([(path, "", LEGACY)])[0][1] == SPLIT


def test_a_new_file_unlike_any_deleted_one_keeps_its_empty_baseline(repository: Path):
    commit(repository, {"src/m.py": LEGACY})
    path = move(repository, "src/m.py", "src/other.py", "def other():\n    return 42\n")
    assert with_origins([(path, "", path.read_text())])[0][1] == ""


def test_a_deleted_file_with_the_same_name_wins(repository: Path):
    commit(repository, {"src/a/m.py": LEGACY, "src/b/n.py": LEGACY})
    (repository / "src/b/n.py").unlink()
    path = move(repository, "src/a/m.py", "src/c/m.py", LEGACY.replace("count", "size"))
    assert with_origins([(path, "", path.read_text())])[0][1] == LEGACY


def test_a_file_with_a_baseline_keeps_it(repository: Path):
    commit(repository, {"src/m.py": LEGACY})
    path = move(repository, "src/m.py", "src/n.py", LEGACY)
    assert with_origins([(path, "x = 1\n", LEGACY)])[0][1] == "x = 1\n"
