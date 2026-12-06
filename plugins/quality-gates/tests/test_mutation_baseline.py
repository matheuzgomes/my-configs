import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

PLUGIN = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def baseline_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mutation_baseline", PLUGIN / "scripts" / "mutation_baseline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def results(tmp_path: Path) -> Path:
    return tmp_path / "mutmut-results.txt"


@pytest.fixture
def baseline(tmp_path: Path) -> Path:
    return tmp_path / "mutation-baseline.json"


def mutant(module: str, status: str, name: str = "x_top__mutmut_1") -> str:
    return f"    quality_gates.{module}.{name}: {status}"


def module_lines(module: str, killed: int, missed: int) -> list[str]:
    return [mutant(module, "killed", f"x_f__mutmut_{i}") for i in range(killed)] + [
        mutant(module, "survived", f"x_g__mutmut_{i}") for i in range(missed)
    ]


def run(baseline_script: ModuleType, results: Path, baseline: Path, lines: list[str], *flags: str) -> int:
    results.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return baseline_script.main(["--results", str(results), "--baseline", str(baseline), *flags])


def test_killed_mutant_counts_for_its_module(baseline_script):
    text = mutant("stop_policy", "killed", "x_release__mutmut_8")

    assert baseline_script.counts(text) == {
        "quality_gates/stop_policy.py": baseline_script.Counts(killed=1, missed=()),
    }


@pytest.mark.parametrize(
    "status",
    ["survived", "timeout", "no tests", "suspicious", "skipped", "segfault", "check was interrupted by user"],
)
def test_every_other_status_is_missed_with_its_name(baseline_script, status):
    text = mutant("stop_policy", status, "x_verdict__mutmut_3")

    assert baseline_script.counts(text) == {
        "quality_gates/stop_policy.py": baseline_script.Counts(
            killed=0, missed=("quality_gates.stop_policy.x_verdict__mutmut_3",)
        ),
    }


def test_class_method_mutant_counts_for_its_module(baseline_script):
    text = mutant("state", "survived", "xǁSessionǁchanged_by__mutmut_2")

    assert baseline_script.counts(text) == {
        "quality_gates/state.py": baseline_script.Counts(
            killed=0, missed=("quality_gates.state.xǁSessionǁchanged_by__mutmut_2",)
        ),
    }


def test_lines_outside_quality_gates_are_ignored(baseline_script):
    text = "\n=== mutmut results ===\n" + mutant("stop_policy", "killed") + "\n\n"

    assert baseline_script.counts(text) == {
        "quality_gates/stop_policy.py": baseline_script.Counts(killed=1, missed=()),
    }


def test_write_records_counts_scores_and_total(baseline_script, results, baseline, capsys):
    lines = module_lines("a", 3, 1) + module_lines("b", 1, 1)

    code = run(baseline_script, results, baseline, lines)

    assert code == 0
    assert baseline.read_text(encoding="utf-8") == """{
  "modules": {
    "quality_gates/a.py": {
      "killed": 3,
      "missed": 1,
      "score": 75.0
    },
    "quality_gates/b.py": {
      "killed": 1,
      "missed": 1,
      "score": 50.0
    }
  },
  "total": 66.67
}
"""
    assert capsys.readouterr().out == "mutation baseline: total 66.67% over 2 modules\n"


def test_check_passes_at_the_baseline(baseline_script, results, baseline, capsys):
    lines = module_lines("a", 9, 1) + module_lines("b", 9, 1)
    run(baseline_script, results, baseline, lines)

    code = run(baseline_script, results, baseline, lines, "--check")

    assert code == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("recorded", "current", "expected"),
    [
        pytest.param(
            module_lines("a", 9, 1),
            module_lines("a", 7, 3),
            "mutation ratchet: quality_gates/a.py: score 70.00% below the baseline 90.00%; missed: "
            "quality_gates.a.x_g__mutmut_0, quality_gates.a.x_g__mutmut_1, quality_gates.a.x_g__mutmut_2\n",
            id="score-falls",
        ),
        pytest.param(
            module_lines("a", 10, 0),
            module_lines("a", 10, 1),
            "mutation ratchet: quality_gates/a.py: score 90.91% below the baseline 100.00%; missed: "
            "quality_gates.a.x_g__mutmut_0\n",
            id="survivor-at-full-score",
        ),
        pytest.param(
            module_lines("a", 9, 1) + module_lines("b", 9, 1),
            module_lines("a", 9, 1),
            "mutation ratchet: quality_gates/b.py: in the baseline but has no mutation results\n",
            id="baseline-without-results",
        ),
        pytest.param(
            module_lines("a", 9, 1),
            module_lines("a", 9, 1) + module_lines("b", 9, 1),
            "mutation ratchet: quality_gates/b.py: no baseline recorded: run make mutate-baseline\n",
            id="results-without-baseline",
        ),
    ],
)
def test_check_fails_on_a_ratchet_or_membership_break(baseline_script, results, baseline, capsys, recorded, current, expected):
    run(baseline_script, results, baseline, recorded)

    code = run(baseline_script, results, baseline, current, "--check")

    assert code == 1
    assert capsys.readouterr().err == expected


def test_check_fails_when_the_total_is_below_the_floor(baseline_script, results, baseline, capsys):
    lines = module_lines("a", 40, 60)
    run(baseline_script, results, baseline, lines)

    code = run(baseline_script, results, baseline, lines, "--check")

    assert code == 1
    assert capsys.readouterr().err == "mutation ratchet: total 40.00% below the floor 62.00%\n"


def test_not_checked_line_fails_and_writes_no_baseline(baseline_script, results, baseline, capsys):
    lines = module_lines("a", 9, 1) + ["    quality_gates.repo.x_top__mutmut_1: not checked"]

    code = run(baseline_script, results, baseline, lines)

    assert code == 1
    assert capsys.readouterr().err == "1 mutants not checked: run make mutate-baseline\n"
    assert not baseline.exists()


def test_results_without_quality_gates_mutants_exit_one(baseline_script, results, baseline, capsys):
    code = run(baseline_script, results, baseline, ["", "=== mutmut results ==="])

    assert code == 1
    assert capsys.readouterr().err == (
        f"no mutation results for quality_gates modules in {results}: run make mutate-baseline\n"
    )


def test_missing_results_file_exits_one(baseline_script, results, baseline, capsys):
    code = baseline_script.main(["--results", str(results), "--baseline", str(baseline)])

    assert code == 1
    assert capsys.readouterr().err == f"no mutation results at {results}: run make mutate-baseline\n"


def test_check_without_a_baseline_exits_one(baseline_script, results, baseline, capsys):
    code = run(baseline_script, results, baseline, module_lines("a", 9, 1), "--check")

    assert code == 1
    assert capsys.readouterr().err == f"no mutation baseline at {baseline}: run make mutate-baseline\n"
