"""The hook handlers: around an edit, around a shell command, and when an agent stops."""

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from quality_gates import (
    client_build,
    config_guard,
    coverage_gate,
    file_gates,
    lint,
    main_edits,
    moves,
    primer,
    repo,
    reports,
    review_gate,
    running,
    runtime,
    shared_checkout,
    shell,
    source,
    state,
    stop_policy,
    suite,
    tools,
    trace,
    working_run,
)
from quality_gates.duplicates import duplicates
from quality_gates.stop_policy import Verdict
from quality_gates.violation import Violation, render_all

PYTHON_SUFFIX = ".py"
FAILURE_EVENT = "PostToolUseFailure"
NEVER_RELEASED = frozenset({*suite.HARD, review_gate.REVIEW_RULE})
KEY_SEPARATOR = "\x1f"
SOURCE = Path(__file__).resolve().parent.parent / "client" / "qg-client.c"
REVIEW_NEXT = "Once these pass, the stop asks for a design review."
NOTED = "small coverage gap, noted without a block"
BUDGET_REACHED = "Context budget reached ("
UNRECOGNIZED = re.compile(r"^(?:\S+: )?error: unrecognized arguments: (?:\S+ +)*?--cov", re.MULTILINE)
COMMIT = re.compile(
    r"(?:^|[;&|({]|\$\(|\b(?:then|do|else)\b)[ \t]*(?:(?:\w+=\S*|env|sudo)[ \t]+)*git"
    r"(?:\s+(?:-[Cc]|--git-dir|--work-tree|--namespace)\s+\S+|\s+-\S+)*\s+commit(?![-\w])",
    re.MULTILINE,
)
REVIEW_BEFORE_COMMIT = (
    "quality-gates: these changes owe a design review. Run the design-reviewer agent "
    "(quality-gates:design-reviewer) and triage its findings before you commit."
)
COVERAGE_OFF = "quality-gates asked pytest for a coverage report and this pytest has no pytest-cov. That option is off for the rest of the session: run the command again."
BUDGETS = {
    "pre-edit": 10,
    "post-edit": 40,
    "pre-bash": 10,
    "pre-agent": 10,
    "post-bash": 100,
    "stop": 160,
    "session-start": 10,
    "subagent-start": 10,
    "user-prompt": 5,
}


def pre_edit(payload: dict) -> dict | None:
    """Deny an edit that loosens gate config, is the main chat's second source file of the turn, or is a session's first edit in a checkout another active session changes; ask about one the guard cannot judge."""
    tool_input = payload.get("tool_input", {})
    raw = tool_input.get("file_path")
    if not raw:
        return None
    path = Path(raw)
    current = repo.text(path)
    proposed = config_guard.proposed_text(tool_input, current or "")
    ruling = config_guard.review(path, current, proposed) if proposed is not None else None
    if ruling is not None:
        return _permission(ruling.permission.value, ruling.reason)
    denied = _shared_checkout(payload, path) or _second_source(payload, path, proposed)
    return None if denied is None else _permission("deny", denied)


def _shared_checkout(payload: dict, path: Path) -> str | None:
    if not shared_checkout.enabled():
        return None
    session_id = payload.get("session_id", "")
    with state.session(session_id) as record:
        return shared_checkout.review(record, session_id, path, payload.get("agent_id") or state.MAIN)


def _second_source(payload: dict, path: Path, proposed: str | None) -> str | None:
    if not main_edits.enabled():
        return None
    with state.session(payload.get("session_id", "")) as record:
        return main_edits.review(record, path, payload.get("agent_id") or state.MAIN, proposed)


def _permission(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def user_prompt(payload: dict) -> None:
    """Start a turn: the main chat may edit one source file again."""
    if main_edits.enabled():
        with state.session(payload.get("session_id", "")) as record:
            main_edits.begin_turn(record)


def post_edit(payload: dict) -> dict | None:
    """Block with the violations the edit left in the lines the session changed in the file.

    Only Python files inside a git repository and not ignored by git are gated; scratch files elsewhere, or ignored by
    the repository, are neither checked nor remembered, so the stop and the design review ignore them too.
    """
    edited = _edited(payload)
    if edited is None:
        return None
    path, current = edited
    original, released = _remember_edit(payload, path, current)
    violations = _fresh([(path, original, current)], released)
    if not violations:
        return None
    return {"decision": "block", "reason": f"quality-gates: fix these in {path.name} now.\n{render_all(violations)}"}


def _edited(payload: dict) -> tuple[Path, str] | None:
    """The edited Python file inside a repository and not ignored by git, with its current text."""
    response: dict = payload.get("tool_response") or {}
    raw = response.get("filePath") or payload.get("tool_input", {}).get("file_path")
    if not raw:
        return None
    path = Path(raw)
    if path.suffix != PYTHON_SUFFIX or not repo.in_repository(path) or repo.ignored(path):
        return None
    current = repo.text(path)
    return None if current is None else (path, current)


def _remember_edit(payload: dict, path: Path, current: str) -> tuple[str, set[str]]:
    """Record the edit in the session; return the file's text before its first edit and the keys the session released."""
    response: dict = payload.get("tool_response") or {}
    with state.session(payload.get("session_id", "")) as record:
        agent = payload.get("agent_id") or state.MAIN
        original = record.remember(str(path), _original(path, response, current), agent)
        main_edits.taken_over(record, [path], agent)
        record.changed_by(agent, [str(repo.project_of(path))])
        released = set(record.released)
    return original, released


def after_crash(event: str, payload: dict, note: str) -> None:
    """Keep what a crashed event left unchecked: an edited Python file for the stop, any other event as not checked."""
    if event != "post-edit":
        _record_unchecked(payload, [note])
        return
    edited = _edited(payload)
    if edited is not None:
        _remember_edit(payload, *edited)


def pre_bash(payload: dict) -> dict | None:
    """Note the tree before a shell command, and deny the main chat's commit while its changes owe a design review."""
    cwd: str | None = payload.get("cwd")
    with state.session(payload.get("session_id", "")) as record:
        shell.before(record, cwd, payload.get("tool_use_id", ""))
        main_edits.before_shell(
            record,
            record.pending[payload.get("tool_use_id", "")],
            payload.get("agent_id") or state.MAIN,
        )
        tool_input: dict = payload.get("tool_input", {})
        if tool_input.get("run_in_background") and suite.COMMAND.search(str(tool_input.get("command") or "")):
            running.test_started(record, payload.get("tool_use_id", ""))
        owes = _commit_owes_review(record, payload)
    return _permission("deny", REVIEW_BEFORE_COMMIT) if owes else None


def _commit_owes_review(record: state.Session, payload: dict) -> bool:
    """Whether the main chat's command commits while a review is owed; an owed triage never denies, so the gate cannot loop once the rounds are spent."""
    command = str(payload.get("tool_input", {}).get("command") or "")
    if payload.get("agent_id") or not review_gate.enabled() or not COMMIT.search(command):
        return False
    owed = review_gate.owed(record.originals, record.review, {})
    return any(violation.rule == review_gate.REVIEW_RULE for violation in owed)


def pre_agent(payload: dict) -> dict | None:
    """Deny a design reviewer once the session has had its allowed reviews; any other agent may start."""
    subagent = payload.get("tool_input", {}).get("subagent_type")
    if not (isinstance(subagent, str) and review_gate.is_reviewer_name(subagent)):
        return None
    with state.session(payload.get("session_id", "")) as record:
        if review_gate.asks_review(record.review, review_gate.fingerprint(record.originals)):
            return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": review_gate.TOO_MANY_REVIEWS,
        }
    }


def post_bash(payload: dict) -> dict | None:
    """Block with the violations a shell command left in the Python files it changed, which no edit hook sees."""
    agent = payload.get("agent_id") or state.MAIN
    cwd: str | None = payload.get("cwd")
    command: str | None = payload.get("tool_input", {}).get("command")
    with state.session(payload.get("session_id", "")) as record:
        changes = shell.after(record, cwd, payload.get("tool_use_id", ""), agent)
        paths = [path for path, _, _ in changes]
        if changes:
            record.changed_by(agent, {str(repo.project_of(path)) for path in paths})
        main_edits.taken_over(record, paths, agent)
        over = main_edits.after_shell(record, paths, agent)
        suite.record_run(record, payload)
        released = set(record.released)
        touched = _repositories(record)
    trace.published(command, cwd, _stdout(payload), touched)
    if UNRECOGNIZED.search(suite.output(payload)):
        reports.coverage_off(payload.get("session_id", ""))
        return _answer_to(payload, COVERAGE_OFF)
    return _shell_answer(payload, over, _fresh(changes, released))


def _shell_answer(payload: dict, over: str | None, violations: list[Violation]) -> dict | None:
    lines = [] if over is None else [over]
    if violations:
        lines.append(f"quality-gates: a shell command changed Python; fix these now.\n{render_all(violations)}")
    return _answer_to(payload, "\n".join(lines)) if lines else None


def _answer_to(payload: dict, reason: str) -> dict:
    """The answer that stops a shell command's event with the reason: as context after a failure, as a block otherwise."""
    if payload.get("hook_event_name") == FAILURE_EVENT:
        return {"hookSpecificOutput": {"hookEventName": FAILURE_EVENT, "additionalContext": reason}}
    return {"decision": "block", "reason": reason}


def _fresh(changes: list[shell.Change], released: set[str]) -> list[Violation]:
    return [
        violation
        for path, original, current in moves.with_origins(changes)
        for violation in file_gates.check(path, original, current)
        if violation.key not in released and not lint.deferred_to_stop(violation.rule)
    ]


def _original(path: Path, response: dict, current: str) -> str:
    if isinstance(response.get("originalFile"), str):
        return response["originalFile"]
    if response.get("type") == "create":
        return ""
    hunks = response.get("structuredPatch")
    rebuilt = source.unpatched(current, hunks) if hunks else None
    return repo.head_text(path) if rebuilt is None else rebuilt


class _Run(NamedTuple):
    """Whose stop is being judged: the session and the agent."""

    session_id: str
    agent: str


def stop(payload: dict) -> dict | None:
    """Block the stop while the session's changes have violations or owe a design review, under the stop policy."""
    session_id = payload.get("session_id", "")
    agent = payload.get("agent_id") or state.MAIN
    with state.session(session_id) as record:
        if review_gate.is_reviewer(payload):
            running.ended(record, agent)
            review_gate.record_review(record, payload)
            return None
        if agent == state.MAIN:
            suite.record_run(record, payload)
        if _idle(record, agent, session_id):
            return None
        edits = _edits_owed(record, agent, payload)
        if edits is not None:
            return edits
        snapshot = record
    if agent != state.MAIN and _over_budget(payload):
        _track(session_id, agent, None, snapshot.clock)
        return None
    run = _Run(session_id, agent)
    owed = _owed(snapshot, agent, payload)
    kept = _kept(snapshot, agent, owed)
    found = _split(_unreleased(owed, kept), agent)
    justified = _justifications(found.soft, stop_policy.last_reply(payload))
    decision = _decide(run, snapshot, found, kept, justified)
    _note(found.minor)
    log: str | None = _release(decision, found.soft, justified, payload)
    if agent == state.MAIN:
        _trace_main(decision, snapshot, found.hard, owed, session_id)
    answer = _hint_review(_answer(decision, found, justified, log), snapshot, agent, found, payload)
    _track(session_id, agent, answer, snapshot.clock)
    return answer


def _idle(record: state.Session, agent: str, session_id: str) -> bool:
    """True when the main chat has nothing to judge: a subagent or a background test run is still working, or no change came since its last allowed stop."""
    return agent == state.MAIN and (
        running.any_working(record)
        or running.tests_running(record, _report_time(session_id))
        or record.clock == record.settled
    )


def _report_time(session_id: str) -> float | None:
    """The modification time of the session's pytest report, None when no report was written."""
    try:
        return reports.path_for(session_id).stat().st_mtime
    except OSError:
        return None


def _edits_owed(record: state.Session, agent: str, payload: dict) -> dict | None:
    if agent != state.MAIN or payload.get("stop_hook_active"):
        return None
    reason = main_edits.owed(record)
    return None if reason is None else {"decision": "block", "reason": reason}


class _Result(NamedTuple):
    """The last tool result of a transcript's user line: whether it is an error, and its text."""

    is_error: bool
    text: str


def _over_budget(payload: dict) -> bool:
    """True when the subagent's last tool result is an error that starts with the budget denial, which leaves it no tool to fix its files."""
    path: str = payload.get("agent_transcript_path") or ""
    results = (result for result in map(_result, stop_policy.lines_backwards(Path(path))) if result is not None)
    try:
        last: _Result | None = next(results, None)
    except OSError:
        return False
    return last is not None and last.is_error and last.text.startswith(BUDGET_REACHED)


def _result(line: bytes) -> _Result | None:
    """The last tool result in a transcript's user line, or None for any other line."""
    try:
        entry: dict = json.loads(line)
    except ValueError:
        return None
    content: list = entry.get("message", {}).get("content", []) if isinstance(entry, dict) and entry.get("type") == "user" else []
    results: list[dict] = [part for part in content if isinstance(part, dict) and part.get("type") == "tool_result"]
    if not results:
        return None
    result: dict = results[-1]
    text = result.get("content", "")
    return _Result(result.get("is_error") is True, text if isinstance(text, str) else json.dumps(text))


def _track(session_id: str, agent: str, answer: dict | None, judged_at: int) -> None:
    """Note the clock the main chat's allowed stop judged; note a subagent as working while its stop is blocked, and as ended once its stop is allowed."""
    blocked = answer is not None and answer.get("decision") == "block"
    with state.session(session_id) as record:
        if agent == state.MAIN:
            if not blocked:
                record.settled = judged_at
        elif blocked:
            running.seen(record, agent)
        else:
            running.ended(record, agent)


class _Found(NamedTuple):
    """The owed violations of one stop: those that block, those the policy may release, and the small coverage gaps noted without a block."""

    hard: list[Violation]
    soft: list[Violation]
    minor: list[Violation]


def _split(violations: list[Violation], agent: str) -> _Found:
    minor = coverage_gate.minor(violations)
    rest = [violation for violation in violations if violation not in minor]
    if agent != state.MAIN:
        return _Found([], rest, minor)
    hard = [violation for violation in rest if violation.rule in NEVER_RELEASED]
    return _Found(hard, [violation for violation in rest if violation.rule not in NEVER_RELEASED], minor)


def _note(minor: list[Violation]) -> None:
    """Trace the small coverage gaps this stop noted without a block."""
    if minor:
        trace.record(trace.RELEASED, [(violation, NOTED) for violation in minor])


def _unreleased(violations: list[Violation], released: set[str]) -> list[Violation]:
    return [violation for violation in violations if violation.key not in released or violation.rule in NEVER_RELEASED]


def _justifications(soft: list[Violation], reply: str) -> dict[str, str]:
    """The why the reply gives each soft violation, by violation key; a violation the reply does not justify is absent."""
    return {violation.key: why for violation in soft if (why := stop_policy.justification(reply, violation)) is not None}


def _kept(record: state.Session, agent: str, owed: list[Violation]) -> set[str]:
    """The released keys that stay released: those still present, and those of files this stop did not judge."""
    present = {violation.key for violation in owed}
    judged = set(record.files_of(agent))
    return {key for key in record.released if key in present or key.partition(KEY_SEPARATOR)[0] not in judged}


def _decide(run: _Run, snapshot: state.Session, found: _Found, kept: set[str], justified: dict[str, str]) -> stop_policy.Decision:
    violations = found.hard + found.soft
    with state.session(run.session_id) as record:
        record.base.update(snapshot.base)
        record.covered = snapshot.covered
        record.checked = snapshot.checked
        record.base_unable = snapshot.base_unable
        record.released[:] = [key for key in record.released if key in kept]
        unjustified = [violation.key for violation in found.soft if violation.key not in justified]
        decision = stop_policy.decide(record.stops.get(run.agent, {}), [violation.key for violation in violations], [violation.key for violation in found.hard], unjustified)
        record.stops[run.agent] = decision.record
        record.released.extend(violation.key for violation, _ in _let_through(decision, found.soft, justified))
        record.released.extend(violation.key for violation in found.minor)
        if decision.verdict != Verdict.CLEAN:
            stop_policy.log_block(run.session_id, run.agent, decision, violations)
    return decision


def _let_through(decision: stop_policy.Decision, soft: list[Violation], justified: dict[str, str]) -> list[tuple[Violation, str]]:
    """The releasable violations this stop released, each with its why: the reply's justification, or UNANSWERED; a hard rule is never let through, whoever owes it."""
    return [(violation, justified.get(violation.key, stop_policy.UNANSWERED)) for violation in soft if violation.key in decision.released and violation.rule not in NEVER_RELEASED]


def _release(decision: stop_policy.Decision, soft: list[Violation], justified: dict[str, str], payload: dict) -> str | None:
    """Log and trace the violations this stop let through; the log's path, None when it let none through."""
    released = _let_through(decision, soft, justified)
    if not released:
        return None
    trace.record(trace.RELEASED, released)
    return str(stop_policy.release(released, payload.get("session_id", "")))


def _forget_fixed(snapshot: state.Session, owed: list[Violation]) -> None:
    """Drop, in each judged repository, the released entries of the files this stop judged that no owed violation matches any more."""
    for top in _tops(snapshot.originals):
        trace.forget_fixed(top, trace.identities(owed, top), trace.judged_files(snapshot.originals, top))


def _trace_main(decision: stop_policy.Decision, snapshot: state.Session, hard: list[Violation], owed: list[Violation], session_id: str) -> None:
    _forget_fixed(snapshot, owed)
    if decision.verdict == Verdict.CLEAN:
        names: list[str] = [*snapshot.originals, *snapshot.traced]
        for top in _tops(names):
            trace.settle(top, trace.judged_files(names, top))
        with state.session(session_id) as record:
            record.traced = []
    elif hard:
        trace.record(trace.PENDING, [(violation, violation.message) for violation in hard])
        paths: set[str] = {violation.path for violation in hard}
        with state.session(session_id) as record:
            record.traced = sorted({*record.traced, *paths})


def _tops(names: Iterable[str]) -> list[Path]:
    tops = (repo.containing(Path(name).parent) for name in names)
    return list(dict.fromkeys(top for top in tops if top is not None))


def _repositories(record: state.Session) -> list[Path]:
    return list(dict.fromkeys([*_tops(record.originals), *(Path(name) for name in record.watched)]))


def _owed(record: state.Session, agent: str, payload: dict) -> list[Violation]:
    originals = record.files_of(agent)
    session_id = payload.get("session_id", "")
    found, changed = _session_violations(originals)
    tests = suite.owed(record, agent, changed, session_id)
    uncovered = [] if tests else _coverage(record, moves.with_origins(_session_changes(originals)), changed, _Run(session_id, agent))
    found = found + tests + uncovered
    if _unreleased(found, set(record.released)) or payload.get("agent_id") or not review_gate.enabled():
        return found
    return found + review_gate.owed(originals, record.review, payload)


def _coverage(record: state.Session, changes: list[shell.Change], changed: list[Path], run: _Run) -> list[Violation]:
    plans = [(top, group, suite.planned_tests(record, top, changed, run.session_id)) for top, group in _by_project(changes).items()]
    measured = suite.session_coverage(record, run.agent, run.session_id, plans[0][0]) if len(plans) == 1 else None
    key = _coverage_key(plans, suite.last_run(record, plans[0][0]).get("coverage") if measured is not None else None)
    if record.covered.get("key") == key:
        return [Violation(*row) for row in record.covered["found"]]
    found = [violation for top, group, tests in plans for violation in _repository_coverage(top, group, tests, measured)]
    record.covered = {"key": key, "found": [[item.path, item.line, item.rule, item.message, item.anchor] for item in found]}
    return found


def _by_project(changes: list[shell.Change]) -> dict[Path, list[shell.Change]]:
    groups: dict[Path, list[shell.Change]] = {}
    for change in changes:
        if repo.containing(change[0].parent) is not None:
            groups.setdefault(repo.project_of(change[0]), []).append(change)
    return groups


def _coverage_key(plans: list[tuple[Path, list[shell.Change], list[str]]], stamp: int | None) -> str:
    shape = [[str(top), [[str(path), current] for path, _, current in group], tests] for top, group, tests in plans]
    return hashlib.sha256(json.dumps([shape, stamp]).encode()).hexdigest()


def _repository_coverage(top: Path, group: list[shell.Change], tests: list[str], measured: dict[str, set[int]] | None) -> list[Violation]:
    found = coverage_gate.owed(top, group, tests, measured) or []
    if len(tests) <= working_run.MAX_TESTS:
        return found
    return [violation for violation in found if violation.anchor != coverage_gate.UNIMPORTED_ANCHOR]


def _session_violations(originals: dict[str, str]) -> tuple[list[Violation], list[Path]]:
    found: list[Violation] = []
    changed: dict[Path, frozenset[int]] = {}
    for path, original, current in moves.with_origins(_session_changes(originals)):
        found += file_gates.check(path, original, current)
        if lines := source.changed_lines(original, current):
            changed[path] = lines
    if changed:
        found += duplicates(changed)
    return found, list(changed)


def _session_changes(originals: dict[str, str]) -> list[shell.Change]:
    changes: list[shell.Change] = []
    for name, original in originals.items():
        path = Path(name)
        current = repo.text(path) if path.suffix == PYTHON_SUFFIX else None
        if current is not None:
            changes.append((path, original, current))
    return changes


def _answer(decision: stop_policy.Decision, found: _Found, justified: dict[str, str], log: str | None) -> dict | None:
    """The block listing only the violations still inside their budget, or the system message for those let through or left open."""
    if decision.verdict == Verdict.CLEAN:
        return None
    if decision.blocking:
        return _block(decision, found, justified, log)
    messages = []
    if released := _let_through(decision, found.soft, justified):
        messages.append(f"quality-gates let {len(released)} violation(s) through after {stop_policy.BLOCKS} blocks without progress; logged in {log}")
    if decision.left_open:
        messages.append(stop_policy.left_open(len(decision.left_open)))
    return {"systemMessage": "\n".join(messages)} if messages else None


def _block(decision: stop_policy.Decision, found: _Found, justified: dict[str, str], log: str | None) -> dict:
    blocking = [violation for violation in found.hard + found.soft if violation.key in decision.blocking]
    never = _never([violation for violation in found.hard if violation.key in decision.blocking])
    reason = stop_policy.reason(decision.verdict, render_all(blocking), never)
    if released := _let_through(decision, found.soft, justified):
        reason += f"\n{len(released)} other violation(s) were let through and logged in {log}."
    return {"decision": "block", "reason": reason}


def _hint_review(answer: dict | None, record: state.Session, agent: str, found: _Found, payload: dict) -> dict | None:
    if not answer or answer.get("decision") != "block" or agent != state.MAIN:
        return answer
    if any(violation.rule == review_gate.REVIEW_RULE for violation in found.hard + found.soft):
        return answer
    if review_gate.enabled() and review_gate.owed(record.files_of(agent), record.review, payload):
        answer["reason"] += f"\n{REVIEW_NEXT}"
    return answer


def _never(hard: list[Violation]) -> list[str]:
    return sorted({violation.rule for violation in hard})


def _stdout(payload: dict) -> str:
    response = payload.get("tool_response")
    return str(response.get("stdout") or "") if isinstance(response, dict) else ""


def _record_unchecked(payload: dict, new: list[str]) -> None:
    cwd = payload.get("cwd")
    top: Path | None = repo.containing(Path(cwd)) if cwd else None
    if top is not None:
        trace.unchecked(top, new)


def with_notices(answer: dict | None, payload: dict) -> dict | None:
    """Tell the user and Claude, once per session, about each check that could not run, so a skipped gate is never silent."""
    skipped = tools.skipped()
    if not skipped:
        return answer
    with state.session(payload.get("session_id", "")) as record:
        new = sorted(skipped - set(record.warned))
        record.warned.extend(new)
    if not new:
        return answer
    _record_unchecked(payload, new)
    notice = f"quality-gates could not run these checks, so they passed without checking: {', '.join(new)}"
    merged = dict(answer or {})
    merged["systemMessage"] = "\n".join(filter(None, (merged.get("systemMessage"), notice)))
    event = payload.get("hook_event_name")
    if event in {"PostToolUse", FAILURE_EVENT} and "decision" not in merged:
        context = merged.get("hookSpecificOutput", {}).get("additionalContext")
        merged["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": "\n".join(filter(None, (context, notice)))}
    elif merged.get("decision") == "block":
        merged["reason"] = f"{merged.get('reason', '')}\n{notice}"
    return merged


def session_start(payload: dict) -> dict:
    """Delete the session files nobody has touched for a while, then answer with the primer."""
    state.prune()
    reports.announce(payload)
    client_build.ensure_client(runtime.folder(state.data_folder(), SOURCE.parent.parent), SOURCE)
    return primer.session_start(payload)


HANDLERS: dict[str, Callable[[dict], dict | None]] = {
    "pre-edit": pre_edit,
    "post-edit": post_edit,
    "pre-bash": pre_bash,
    "pre-agent": pre_agent,
    "post-bash": post_bash,
    "stop": stop,
    "session-start": session_start,
    "subagent-start": session_start,
    "user-prompt": user_prompt,
}


def _note_running(event: str, payload: dict) -> None:
    """Note a subagent's sign of life, so the main chat's stop waits while it works."""
    agent = payload.get("agent_id")
    if agent and event != "stop":
        with state.session(payload.get("session_id", "")) as record:
            running.seen(record, agent)


def run(event: str, payload: dict) -> dict | None:
    """Run the event's handler with its budget of seconds for the analyzers, and return the answer with the notices."""
    handler = HANDLERS[event]
    tools.clear_skipped()
    working_run.forget()
    tools.deadline(BUDGETS[event])
    try:
        _note_running(event, payload)
        return with_notices(handler(payload), payload)
    finally:
        tools.deadline(None)
