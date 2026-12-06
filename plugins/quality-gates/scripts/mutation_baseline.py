"""Record or check the mutation score of each quality_gates module.

Run mutmut, then write `mutmut results --all true` into .metrics/mutmut-results.txt. Each line names one mutant as
`quality_gates.<module>.<function>__mutmut_<n>: <status>`. Only `killed` counts as killed; every other status is
missed and its mutant name is kept. Without `--check` the script writes the per-module killed and missed counts,
the scores and the total into mutation-baseline.json. With `--check` it fails when a module's score falls below its
recorded score, when a module is in the baseline but has no results or has results but no baseline, or when the
total falls below TOTAL_FLOOR percent. A `not checked` line means the run is incomplete and nothing is written.
Run it through the Makefile targets mutate-baseline and mutate-check, after mutmut.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

BASELINE: Final[Path] = Path("mutation-baseline.json")
RESULTS: Final[Path] = Path(".metrics/mutmut-results.txt")
TOTAL_FLOOR: Final[float] = 62.0
PREFIX: Final[str] = "quality_gates."
KILLED: Final[str] = "killed"
NOT_CHECKED: Final[str] = ": not checked"
NO_RESULTS_FILE: Final[str] = "no mutation results at {results}: run make mutate-baseline"
NO_RESULTS: Final[str] = "no mutation results for quality_gates modules in {results}: run make mutate-baseline"
NOT_CHECKED_RUN: Final[str] = "{count} mutants not checked: run make mutate-baseline"
NO_BASELINE: Final[str] = "no mutation baseline at {baseline}: run make mutate-baseline"
UNSCORED: Final[str] = "{source}: in the baseline but has no mutation results"
UNRECORDED: Final[str] = "{source}: no baseline recorded: run make mutate-baseline"
RATCHET: Final[str] = "{source}: score {score:.2f}% below the baseline {baseline:.2f}%; missed: {missed}"


class BaselineError(Exception):
    """A run that cannot score or check. The message is the one line shown to the user."""


@dataclass(frozen=True, slots=True)
class Counts:
    killed: int
    missed: tuple[str, ...]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record or check the mutation score per quality_gates module.")
    parser.add_argument("--check", action="store_true", help="fail on a score below the baseline or the total floor")
    parser.add_argument("--results", type=Path, default=RESULTS, help="output of mutmut results --all true")
    parser.add_argument("--baseline", type=Path, default=BASELINE, help="baseline JSON file")
    args = parser.parse_args(argv)
    try:
        if args.check:
            return _check(args.results, args.baseline)
        _write(args.results, args.baseline)
    except BaselineError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


def counts(results: str) -> dict[str, Counts]:
    tally: dict[str, Counts] = {}
    for line in results.splitlines():
        mutant = _mutant(line.strip())
        if mutant is not None:
            module, name, status = mutant
            tally[module] = _add(tally.get(module, Counts(killed=0, missed=())), name, status)
    return tally


def _mutant(line: str) -> tuple[str, str, str] | None:
    if not line.startswith(PREFIX):
        return None
    name, _, status = line.partition(": ")
    module = name.split(".")[1]
    return f"quality_gates/{module}.py", name, status


def _add(known: Counts, name: str, status: str) -> Counts:
    if status == KILLED:
        return Counts(killed=known.killed + 1, missed=known.missed)
    return Counts(killed=known.killed, missed=(*known.missed, name))


def _write(results: Path, baseline: Path) -> None:
    modules: dict[str, Counts] = _collect(results)
    total: float = _total(modules)
    scores: dict[str, dict[str, int | float]] = {source: _entry(module) for source, module in sorted(modules.items())}
    baseline.write_text(
        json.dumps({"total": total, "modules": scores}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(f"mutation baseline: total {total:.2f}% over {len(scores)} modules\n")


def _check(results: Path, baseline: Path) -> int:
    recorded: dict[str, dict[str, int | float]] = _recorded(baseline)
    modules: dict[str, Counts] = _collect(results)
    total: float = _total(modules)
    failures = [*_membership_failures(recorded, modules), *_ratchet_failures(recorded, modules)]
    if total < TOTAL_FLOOR:
        failures.append(f"total {total:.2f}% below the floor {TOTAL_FLOOR:.2f}%")
    for line in failures:
        sys.stderr.write(f"mutation ratchet: {line}\n")
    return 1 if failures else 0


def _membership_failures(recorded: dict[str, dict[str, int | float]], modules: dict[str, Counts]) -> list[str]:
    unscored = [UNSCORED.format(source=source) for source in recorded if source not in modules]
    unrecorded = [UNRECORDED.format(source=source) for source in modules if source not in recorded]
    return unscored + unrecorded


def _ratchet_failures(recorded: dict[str, dict[str, int | float]], modules: dict[str, Counts]) -> list[str]:
    failures: list[str] = []
    for source, module in modules.items():
        baseline_score: float | None = recorded.get(source, {}).get("score")
        score: float = _percent(module.killed, len(module.missed))
        if baseline_score is not None and score < baseline_score:
            missed = ", ".join(module.missed)
            failures.append(RATCHET.format(source=source, score=score, baseline=baseline_score, missed=missed))
    return failures


def _recorded(baseline: Path) -> dict[str, dict[str, int | float]]:
    if not baseline.is_file():
        raise BaselineError(NO_BASELINE.format(baseline=baseline))
    modules: dict[str, dict[str, int | float]] = json.loads(baseline.read_text(encoding="utf-8"))["modules"]
    return modules


def _collect(results: Path) -> dict[str, Counts]:
    text = _read(results)
    not_checked = sum(1 for line in text.splitlines() if line.strip().endswith(NOT_CHECKED))
    if not_checked:
        raise BaselineError(NOT_CHECKED_RUN.format(count=not_checked))
    modules = counts(text)
    if not modules:
        raise BaselineError(NO_RESULTS.format(results=results))
    return modules


def _read(results: Path) -> str:
    if not results.is_file():
        raise BaselineError(NO_RESULTS_FILE.format(results=results))
    return results.read_text(encoding="utf-8")


def _entry(module: Counts) -> dict[str, int | float]:
    missed = len(module.missed)
    return {"killed": module.killed, "missed": missed, "score": _percent(module.killed, missed)}


def _total(modules: dict[str, Counts]) -> float:
    killed = sum(module.killed for module in modules.values())
    missed = sum(len(module.missed) for module in modules.values())
    return _percent(killed, missed)


def _percent(killed: int, missed: int) -> float:
    return round(100 * killed / (killed + missed), 2)


if __name__ == "__main__":
    raise SystemExit(main())
