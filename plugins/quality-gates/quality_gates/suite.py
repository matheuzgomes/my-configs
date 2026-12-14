"""Test runs: which shell commands ran tests, and whether those runs settle the session's Python changes.

A run is counted by its output, not by its exit code, so `| tail` or `|| true` cannot hide a failure.
A run that left a junit report is judged case by case: no test that passed before the session may start failing,
no test that failed earlier in the session may go unrun or vanish, and no changed test file may go unrun unless the
repository's test configuration deselects it. A run without a report is judged by its summary, which must show a pass
after the last Python change.
When the session's runs leave tests unrun, or a repository with changed test files has no run that covers them, the
gate runs the planned test files itself on a copy of the working tree. A case the session ran after the last change
keeps the session's outcome, and a collection error takes out only the file it names.
"""

import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from quality_gates import baseline, environment, repo, reports, source, trace, working_run
from quality_gates.state import MAIN, Session
from quality_gates.violation import Violation

RULE = "tests-green"
NEW_RULE = "tests-new-failure"
ADDED_RULE = "tests-added-failing"
NOT_RUN_RULE = "tests-not-run"
REMOVED_RULE = "tests-removed"
HARD = frozenset({NEW_RULE, NOT_RUN_RULE})
LISTED = 20
SAME_RUN_NS = 30 * 1_000_000_000
COMMAND = re.compile(
    r"(?:^|[\s;&|(/])(?:py\.test|pytest|tox|nox)\b|-m\s+(?:pytest|unittest)\b|\b(?:make|just)\s+(?:[-\w=.]+\s+)*?(?:tests?|check)\b"
)
PASSED = re.compile(r"\b\d+ passed\b|^Ran \d+ tests? in .*\n+OK\b", re.MULTILINE)
FAILED = re.compile(r"\b[1-9]\d* (?:failed|errors?)\b|^FAILED\b", re.MULTILINE)
TAIL_BYTES = 16_384
MAX_UNABLE = 2
MISSING ="no test run passed after the last Python change: run the tests that cover it and let the summary show"
FAILING = "the last test run failed: make the suite pass; never weaken or delete a test to get there"
NEW = "{name} passed before your changes and fails now: fix the code; never weaken, skip or delete the test"
ADDED = "{name} is a test you added and it fails: make it pass, or remove it and say in the reply why it cannot run here"
NOT_RERUN = "{name} failed earlier in this session and the last run did not run it: run it again and make it pass"
LEFT_OUT = "{name} failed earlier in this session and the repository's own test configuration leaves it out of a run: make it pass where it can run, or say in the reply why it cannot run here"
REMOVED = "{name} failed earlier in this session and is gone now: restore it, or say in the reply why what it checked no longer exists"
SKIPPED = "{name} failed earlier in this session and the last run skipped it: make it run and pass, or say in the reply why it cannot run here"
UNRUN = "the last run ran no test of this file, which you changed: run it"
INTERNAL = "the last test run hit a pytest internal error: read its output, fix what broke the run, and run the tests again"
INTERNAL_CASE = "pytest::internal"
MORE = "and {count} more tests fail or were not run, in {files}"


@dataclass(frozen=True, slots=True)
class _Check:
    """What the owed check knows: the session, its last Python change, the changed files, the report judged, the files the gate ran itself, the files pytest deselects, and the files the agent edited (None for the main thread)."""

    record: Session
    last: int
    changed: list[Path]
    report: reports.Report
    ran: frozenset[str] = frozenset()
    deselected: frozenset[str] = frozenset()
    own: frozenset[str] | None = None

    @property
    def failed(self) -> frozenset[str]:
        """The failing cases of the report, without the pytest internal error."""
        return self.report.failed - {INTERNAL_CASE}


@dataclass(frozen=True, slots=True)
class _Own:
    """The gate's own run: its report, the absolute paths of the test files it ran and of those pytest deselects, and the repositories it had a plan for."""

    report: reports.Report
    ran: frozenset[str]
    deselected: frozenset[str]
    roots: frozenset[str]


_EMPTY = reports.Report(0, frozenset(), frozenset())


def outcome(payload: dict) -> bool | None:
    """True when the shell command ran tests that all passed, False when any failed, None when it ran none."""
    command: str | None = payload.get("tool_input", {}).get("command")
    if not command or not COMMAND.search(command):
        return None
    text = output(payload)
    if FAILED.search(text):
        return False
    return True if PASSED.search(text) else None


def record_run(record: Session, payload: dict) -> None:
    """Note the shell command's test run, if it made one, after every change it made.

    A run that left a fresh junit report with at least one case is recorded by its cases, any other by its summary.
    The run is kept under the project its command ran in.
    """
    key = _run_key(payload)
    session_id = payload.get("session_id", "")
    report = reports.fresh(session_id, _latest_stamp(record))
    if report is not None and (report.passed or report.failed or report.skipped):
        _record_report(record, _project_key(key, report), report, session_id)
        return
    green = outcome(payload)
    if green is not None:
        record.clock += 1
        record.tested[key] = {"at": record.clock, "green": green, "stamp": record.tested.get(key, {}).get("stamp")}


def _run_key(payload: dict) -> str:
    command: str | None = payload.get("tool_input", {}).get("command")
    if "cwd" not in payload and not (command and re.search(r"\bcd\b", command)):
        return ""
    top = repo.project(trace.command_directory(command, environment.cwd(payload)))
    return "" if top is None else str(top)


def _project_key(key: str, report: reports.Report) -> str:
    if not key or Path(key) != repo.containing(Path(key)):
        return key
    first: str = sorted(report.passed | report.failed | report.skipped)[0]
    name: str | None = baseline.file_of(baseline.known(Path(key)), first)
    return key if name is None else str(repo.project_of(Path(key) / name))


def _latest_stamp(record: Session) -> int | None:
    return max((run["stamp"] for run in record.tested.values() if run.get("stamp") is not None), default=None)


def owed(record: Session, agent: str, changed: list[Path], session_id: str = "") -> list[Violation]:
    """Violations for each project whose changed Python the session's test runs do not settle."""
    if not _latest_of(record.edited, agent):
        return []
    return [
        found
        for top in _test_roots(changed)
        for found in _owed_in(record, agent, [path for path in changed if repo.project_of(path) == top], top, session_id)
    ]


def _owed_in(record: Session, agent: str, changed: list[Path], top: Path, session_id: str) -> list[Violation]:
    """The violations of one repository, judged against its own last test run."""
    last = _last_change(record, agent, top)
    run = last_run(record, top)
    if run["at"] > last and "failed" not in run:
        return _unfailed(run, [top], last)
    report = _judged(run, last, session_id, _run_key_of(record, top))
    check = _Check(record, last, changed, report or _EMPTY, own=_own_of(record, agent))
    names = {top: baseline.known(top)}
    if report is not None and not _gaps(check, names):
        return _finish(check, names, _found(check, names))
    return _with_own(check, names, session_id, judged=report is not None)


def last_run(record: Session, top: Path) -> dict:
    """The project's last test run, else the run of the nearest folder above it up to its repository root, else the run of no repository, else a run at clock zero that failed."""
    return record.tested.get(_run_key_of(record, top)) or {"at": 0, "green": False}


def _run_key_of(record: Session, top: Path) -> str:
    """The key of the run last_run answers for the project: the project's own run, else the run of the nearest folder above it up to its repository root, else the run of no repository."""
    return next((key for key in _folder_keys(top) if key in record.tested), "")


def _folder_keys(top: Path) -> list[str]:
    ancestors = [top, *top.parents]
    root = repo.containing(top)
    reach = ancestors.index(root) + 1 if root in ancestors else 1
    return [str(folder) for folder in ancestors[:reach]]


def _unfailed(run: dict, roots: list[Path], last: int) -> list[Violation]:
    """The answer for a last run that has no case outcomes: nothing owed when it was green, the failing message otherwise."""
    return [] if run["green"] else _each(roots, FAILING, last)


def _judged(run: dict, last: int, session_id: str, key: str) -> reports.Report | None:
    """The report kept for the run's repository key when that run came after the last change and the report is still the one it stamped; None otherwise."""
    if run["at"] <= last:
        return None
    return _report(session_id, key, run.get("stamp"))


def _gaps(check: _Check, names: dict[Path, frozenset[str]]) -> bool:
    """Whether the report leaves an earlier failure unsettled or a changed test file unrun in any repository."""
    return any(_earlier(check, top, known) or _unrun(check, top, known) for top, known in names.items())


def _with_own(check: _Check, names: dict[Path, frozenset[str]], session_id: str, *, judged: bool) -> list[Violation]:
    """The answer once the gate has run the test files itself: its outcomes, overlaid by the session's report where it has one; a repository with a plan that the gate could not run owes a run. When the gate could not run them and the session's report is judged, an unrun test file is a releasable finding (RULE), not a hard one."""
    own = _own_run(check.record, names, check.changed, session_id)
    if own is None:
        return _finish(check, names, _releasable(_found(check, names))) if judged else _each(list(names), MISSING, check.last)
    merged = replace(check, report=reports.overlay(own.report, check.report), ran=own.ran, deselected=own.deselected)
    found = _found(merged, names)
    if not judged:
        found += _each([top for top in names if str(top) not in own.roots], MISSING, check.last)
    return _finish(merged, names, found)


def _releasable(found: list[Violation]) -> list[Violation]:
    """The found violations with every unrun changed test file turned into a releasable one; a test that failed earlier and was not run again keeps its hard rule."""
    return [replace(violation, rule=RULE) if violation.rule == NOT_RUN_RULE and violation.message == UNRUN else violation for violation in found]


def _own_run(record: Session, names: dict[Path, frozenset[str]], changed: list[Path], session_id: str) -> _Own | None:
    """The outcomes of the gate's own run of the planned test files, reused while the session's clock stays put; None when it cannot run them, and after MAX_UNABLE failed attempts for a clock."""
    plans = _plans(record, list(names), changed, session_id)
    if not plans:
        return None
    key = [record.clock, [[str(top), list(files)] for top, files in plans.items()]]
    if record.checked.get("key") != key:
        if record.checked.get("unable", 0) >= MAX_UNABLE:
            return None
        record.checked = _execute(record, key, plans, names)
    return _answer(record.checked)


def _plans(record: Session, roots: list[Path], changed: list[Path], session_id: str) -> dict[Path, tuple[str, ...]]:
    """The test files the gate runs for each repository, the first MAX_TESTS of them; repositories with none are left out."""
    plans = {top: tuple(planned_tests(record, top, changed, session_id)[: working_run.MAX_TESTS]) for top in roots}
    return {top: files for top, files in plans.items() if files}


def _execute(record: Session, key: list, plans: dict[Path, tuple[str, ...]], names: dict[Path, frozenset[str]]) -> dict:
    """The record's gate run for the key: the outcome sets over every run of the plans, or why there is none. A run that cannot be made counts one more unable attempt than the record's last."""
    runs: list[tuple[Path, working_run.Run]] = []
    for top, files in plans.items():
        run = working_run.run(top, files)
        if run is None:
            return {"key": key, "unable": record.checked.get("unable", 0) + 1}
        runs.append((top, run))
    judged = [run.report for _, run in runs]
    if any(_broken(report) for report in judged):
        return {"key": key, "broken": True}
    return {
        "key": key,
        "passed": _sorted_union([report.passed for report in judged]),
        "failed": _sorted_union([_real_failures(report) for report in judged]),
        "skipped": _sorted_union([report.skipped for report in judged]),
        "ran": sorted(str(top / name) for top, run in runs for name in _collected(names[top], run)),
        "deselected": sorted(str(top / name) for top, run in runs for name in run.deselected),
    }


def _broken(report: reports.Report) -> bool:
    """Whether the run hit a pytest internal error."""
    return INTERNAL_CASE in report.failed


def _real_failures(report: reports.Report) -> frozenset[str]:
    """The failed cases of the report, without the collection errors, which name a file rather than a test."""
    return frozenset(case for case in report.failed if not case.startswith("::"))


def _collected(names: frozenset[str], run: working_run.Run) -> list[str]:
    """The test files of the run that pytest could collect: every file of the run but those a collection error names."""
    errors = {baseline.file_of(names, case) for case in run.report.failed if case.startswith("::")}
    return [name for name in run.files if name not in errors]


def _sorted_union(sets: list[frozenset[str]]) -> list[str]:
    """The union of the sets, sorted."""
    return sorted(frozenset().union(*sets))


def _answer(checked: dict) -> _Own | None:
    """The gate's own outcomes as a report, or None when its last run gave none."""
    if "passed" not in checked:
        return None
    report = reports.Report(0, frozenset(checked["passed"]), frozenset(checked["failed"]), frozenset(checked["skipped"]))
    return _Own(report, frozenset(checked["ran"]), frozenset(checked.get("deselected", [])), frozenset(top for top, _ in checked["key"][1]))


def session_coverage(record: Session, agent: str, session_id: str, top: Path) -> dict[str, set[int]] | None:
    """Per file, the lines the repository's last test run did not execute, when that run came after the agent's last Python change and measured coverage; None otherwise."""
    run = last_run(record, top)
    if run["at"] <= _last_change(record, agent, top):
        return None
    return reports.session_coverage(session_id, run.get("coverage"))


def planned_tests(record: Session, top: Path, changed: list[Path], session_id: str) -> list[str]:
    """The test files a gate run of the repository covers, each once, in this order: the changed test modules, the files of the tests that failed earlier in the session, and the files of the repository's last reported run."""
    names = baseline.known(top)
    found = [_test_file(path, top) for path in changed]
    found += [baseline.file_of(names, case) for case in _failed_before(record, top)]
    found += [baseline.file_of(names, case) for case in _reported_cases(session_id, _run_key_of(record, top))]
    return list(dict.fromkeys(name for name in found if name is not None))


def _reported_cases(session_id: str, key: str) -> list[str]:
    """Every case of the report kept for the repository key's last run, whatever its outcome; none when there is no report."""
    report = reports.read(reports.run_path_for(session_id, key))
    if report is None:
        return []
    return sorted(report.passed | report.failed | report.skipped)


def _record_report(record: Session, key: str, report: reports.Report, session_id: str) -> None:
    record.clock += 1
    record.tested[key] = {
        "at": record.clock,
        "green": not report.failed,
        "stamp": report.stamp,
        "failed": sorted(report.failed),
        "coverage": _coverage_stamp(session_id, report),
    }
    reports.keep(session_id, key)
    if record.edited:
        record.failures[key] = sorted({*record.failures.get(key, []), *report.failed} - {INTERNAL_CASE})


def _coverage_stamp(session_id: str, report: reports.Report) -> int | None:
    """The coverage report's modification time when it belongs to the run that wrote the junit report, else None.

    The run starts at the junit report's timestamp when it has one, and up to SAME_RUN_NS before the report otherwise.
    """
    stamp = reports.coverage_stamp(session_id)
    lower = report.stamp - SAME_RUN_NS if report.started is None else round(report.started * 1_000_000_000)
    if stamp is None or not lower <= stamp <= report.stamp + reports.COVERAGE_WINDOW_NS:
        return None
    return stamp


def _last_change(record: Session, agent: str, top: Path) -> int:
    """The agent's last Python change in the repository when the session recorded one there, else its last change anywhere."""
    return _latest_of(record.edited_in.get(str(top), record.edited), agent)


def _latest_of(clocks: dict[str, int], agent: str) -> int:
    """The latest clock of the clocks, for the main thread; the agent's own clock, 0 when it has none, for a subagent."""
    return max(clocks.values(), default=0) if agent == MAIN else clocks.get(agent, 0)


def _test_roots(changed: list[Path]) -> list[Path]:
    return sorted({top for top in {repo.project_of(path) for path in changed} if _has_tests(top)})


def _has_tests(top: Path) -> bool:
    return any(source.is_test(Path(name)) for name in repo.python_files(top))


def _each(roots: list[Path], message: str, last: int) -> list[Violation]:
    return [Violation(str(top), 1, RULE, message, _debt_anchor(last)) for top in roots]


def _debt_anchor(last: int) -> str:
    """The anchor of a repository's tests-green debt for its last change, which a stop releases as one key."""
    return f"change {last}"


def _report(session_id: str, key: str, stamp: int | None) -> reports.Report | None:
    report = reports.read(reports.run_path_for(session_id, key))
    return report if report is not None and report.stamp == stamp else None


def _found(check: _Check, names: dict[Path, frozenset[str]]) -> list[Violation]:
    """The raw violations of every repository, before the answer is shaped."""
    return [violation for top, known in names.items() for violation in _repository(check, top, known)]


def _finish(check: _Check, names: dict[Path, frozenset[str]], found: list[Violation]) -> list[Violation]:
    """The answer for the violations found: softened across repositories, with the internal error first, or the failing message when nothing else is owed."""
    roots = list(names)
    if len(roots) > 1:
        found = [_soft(violation) for violation in found]
    if roots and INTERNAL_CASE in check.report.failed:
        found.insert(0, Violation(str(roots[0]), 1, RULE, INTERNAL, _debt_anchor(check.last)))
    if not found and _orphaned(check.failed, list(names.values())):
        return _each(roots, FAILING, check.last)
    return found


def _soft(violation: Violation) -> Violation:
    if violation.rule not in HARD:
        return violation
    return replace(violation, rule=RULE)


def _repository(check: _Check, top: Path, names: frozenset[str]) -> list[Violation]:
    failing = _located(names, check.failed)
    earlier = _earlier(check, top, names)
    found: list[Violation] = []
    if failing or earlier:
        old = baseline.old_failures(top, {*failing, *earlier}, check.record.originals, check.record.base.setdefault(str(top), {}), check.record.base_unable)
        if old is None:
            return _unverifiable(check, top, failing, earlier)
        found = _new_failures(check, top, failing, old) + _not_rerun(check, top, earlier, old)
    found += _unrun(check, top, names)
    return _capped(top, found)


def _unverifiable(check: _Check, top: Path, failing: dict[str, str], earlier: dict[str, str]) -> list[Violation]:
    """The answer when the base cannot run: the failing cases owe a passing run; without them, each earlier failure owes its own per-case violation, keeping its hard rule."""
    if failing:
        return [Violation(str(top), 1, RULE, FAILING, _debt_anchor(check.last))]
    return _not_rerun(check, top, earlier, set())


def _located(names: frozenset[str], cases: Iterable[str]) -> dict[str, str]:
    return {case: file for case in cases if (file := baseline.file_of(names, case)) is not None}


def _failed_before(record: Session, top: Path) -> list[str]:
    """The cases seen failing earlier in the session in the project's folders up to its repository root, and those of the run outside every repository, each once."""
    keys = [*_folder_keys(top), ""]
    return list(dict.fromkeys(case for key in keys for case in record.failures.get(key, [])))


def _earlier(check: _Check, top: Path, names: frozenset[str]) -> dict[str, str]:
    settled = check.report.passed | check.failed
    settled |= {f"{_classname(case)}::{_function(case)}" for case in settled if _name(case) != _function(case)}
    return {case: file for case, file in _located(names, _failed_before(check.record, top)).items() if case not in settled and _owned(check, top, file)}


def _owned(check: _Check, top: Path, name: str) -> bool:
    """Whether the file is one the checked agent edited, or any file for the main thread."""
    return check.own is None or str(top / name) in check.own


def _own_of(record: Session, agent: str) -> frozenset[str] | None:
    """The files the agent edited; None for the main thread, which answers for every file."""
    return None if agent == MAIN else frozenset(record.files_of(agent))


def _orphaned(failed: frozenset[str], every: list[frozenset[str]]) -> bool:
    return any(_nowhere(case, every) for case in failed)


def _nowhere(case: str, every: list[frozenset[str]]) -> bool:
    return all(baseline.file_of(names, case) is None for names in every)


def _new_failures(check: _Check, top: Path, failing: dict[str, str], old: set[str]) -> list[Violation]:
    return [_new_violation(check, top, failing[case], case) for case in sorted(failing.keys() - old)]


def _new_violation(check: _Check, top: Path, name: str, case: str) -> Violation:
    if _existed(check, top, name, _function(case)):
        return Violation(str(top / name), 1, NEW_RULE, NEW.format(name=_name(case)), case)
    return Violation(str(top / name), 1, ADDED_RULE, ADDED.format(name=_name(case)), case)


def _not_rerun(check: _Check, top: Path, earlier: dict[str, str], old: set[str]) -> list[Violation]:
    found = [_earlier_violation(check, top, earlier[case], case) for case in sorted(earlier.keys() - old)]
    return [violation for violation in found if violation is not None]


def _earlier_violation(check: _Check, top: Path, name: str, case: str) -> Violation | None:
    path = top / name
    if not _gone(check, path, case):
        if str(path) in check.ran:
            return Violation(str(path), 1, RULE, LEFT_OUT.format(name=_name(case)), case)
        return Violation(str(path), 1, NOT_RUN_RULE, NOT_RERUN.format(name=_name(case)), case)
    if not _existed(check, top, name, _function(case)):
        return None
    text = SKIPPED if case in check.report.skipped else REMOVED
    return Violation(str(path), 1, REMOVED_RULE, text.format(name=_name(case)), case)


def _gone(check: _Check, path: Path, case: str) -> bool:
    return case in check.report.skipped or not _defines(repo.text(path), _function(case)) or _renamed(check, case)


def _existed(check: _Check, top: Path, name: str, function: str) -> bool:
    return _defines(_before(check.record, top, name), function)


def _before(record: Session, top: Path, name: str) -> str | None:
    path = top / name
    if str(path) in record.originals:
        return record.originals[str(path)]
    return _head_text(top, name)


def _head_text(top: Path, name: str) -> str | None:
    shown = subprocess.run(
        ["git", "-C", str(top), "show", f"HEAD:./{name}"],
        capture_output=True,
        env=environment.snapshot(),
    )
    return shown.stdout.decode(errors="replace") if shown.returncode == 0 else None


def _renamed(check: _Check, case: str) -> bool:
    if _name(case) == _function(case):
        return False
    settled = check.report.passed | check.failed | check.report.skipped
    return any(_classname(other) == _classname(case) and _function(other) == _function(case) for other in settled)


def _unrun(check: _Check, top: Path, names: frozenset[str]) -> list[Violation]:
    """The changed test files the run left out, each owing a run; none once the stop released the repository's debt for its last change."""
    if Violation(str(top), 1, RULE, MISSING, _debt_anchor(check.last)).key in check.record.released:
        return []
    ran = {baseline.file_of(names, case) for case in check.failed | check.report.passed | check.report.skipped}
    found: list[Violation] = []
    for path in check.changed:
        module = _test_file(path, top)
        if module is not None and module not in ran and str(path) not in check.deselected:
            found.append(Violation(str(path), 1, NOT_RUN_RULE, UNRUN, module.removesuffix(".py").replace("/", ".")))
    return found


def _test_file(path: Path, top: Path) -> str | None:
    if not path.is_relative_to(top) or not source.is_test_module(path):
        return None
    text = repo.text(path)
    if text is None or not any(function.node.name.startswith("test") for function in source.functions(source.parse(text))):
        return None
    return path.relative_to(top).as_posix()


def _capped(top: Path, found: list[Violation]) -> list[Violation]:
    if len(found) <= LISTED:
        return found
    rest = found[LISTED:]
    files = ", ".join(sorted({Path(violation.path).relative_to(top).as_posix() for violation in rest}))
    return [*found[:LISTED], Violation(str(top), 1, NEW_RULE, MORE.format(count=len(rest), files=files), "more")]


def _defines(text: str | None, function: str) -> bool:
    return text is not None and re.search(rf"^[ \t]*(?:async )?def {re.escape(function)}\(", text, re.MULTILINE) is not None


def _classname(case: str) -> str:
    return case.partition("::")[0]


def _name(case: str) -> str:
    return case.partition("::")[2]


def _function(case: str) -> str:
    return _name(case).partition("[")[0]


def output(payload: dict) -> str:
    """The text of a shell command's run: its error, its stdout, its stderr and the output persisted to a file."""
    response = payload.get("tool_response")
    parts = [str(payload.get("error") or "")]
    if isinstance(response, dict):
        parts += [str(response.get("stdout") or ""), str(response.get("stderr") or ""), _persisted(response)]
    else:
        parts.append(str(response or ""))
    return "\n".join(parts)


def _persisted(response: dict) -> str:
    name = response.get("persistedOutputPath")
    if not name:
        return ""
    try:
        with Path(name).open("rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - TAIL_BYTES))
            return stream.read().decode(errors="replace")
    except OSError:
        return ""
