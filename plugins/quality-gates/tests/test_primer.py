import pytest

from quality_gates import cognitive, integrity, primer, review_gate

DOCUMENTED_CAP = 10_000
LIMIT = 1_800


def text_of(event: str) -> str:
    return primer.session_start({"hook_event_name": event})["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("event", ["SessionStart", "SubagentStart"])
def test_the_primer_names_the_event_it_answers(event: str):
    answer = primer.session_start({"hook_event_name": event})
    assert answer["hookSpecificOutput"]["hookEventName"] == event


def test_a_payload_without_an_event_name_answers_as_session_start():
    assert primer.session_start({})["hookSpecificOutput"]["hookEventName"] == "SessionStart"


@pytest.mark.parametrize("event", ["SessionStart", "SubagentStart"])
def test_the_primer_stays_under_the_limit_and_the_documented_cap(event: str, monkeypatch):
    monkeypatch.setenv(review_gate.SWITCH, "on")
    assert len(text_of(event)) < LIMIT < DOCUMENTED_CAP


@pytest.mark.parametrize(
    ("event", "switch", "phrase", "present"),
    [
        pytest.param("SubagentStart", "on", "design review", False, id="the_subagent_primer_has_no_design_review_line"),
        pytest.param("SessionStart", "off", "design review", False, id="a_disabled_review_leaves_no_design_review_line_in_the_session_primer"),
        pytest.param("SessionStart", "on", "design review", True, id="an_enabled_review_puts_a_design_review_line_in_the_session_primer"),
        pytest.param("SessionStart", "on", "never through **options", True, id="the_hypothesis_rule_forbids_settings_through_unpacked_options"),
        pytest.param("SubagentStart", "on", "never the arguments a fake received", True, id="the_primer_forbids_tests_that_pin_call_arguments"),
        pytest.param("SubagentStart", "on", "before a test, also harmless:writing-tests", True, id="the_subagent_primer_points_test_changes_to_the_skill"),
        pytest.param("SessionStart", "off", "before a test, also harmless:writing-tests", True, id="the_session_primer_points_test_changes_to_the_skill"),
        pytest.param("SubagentStart", "on", "Before you write Python, have harmless:modern-python loaded", True, id="the_subagent_primer_points_python_changes_to_modern_python"),
        pytest.param("SessionStart", "off", "Before you write Python, have harmless:modern-python loaded", True, id="the_session_primer_points_python_changes_to_modern_python"),
    ],
)
def test_the_session_primer_states_a_phrase_only_where_its_rule_applies(event: str, switch: str, phrase: str, *, present: bool, monkeypatch):
    monkeypatch.setenv(review_gate.SWITCH, switch)
    assert (phrase in text_of(event)) is present


def test_the_primer_states_the_hypothesis_minimum_and_the_complexity_limit():
    text = text_of("SessionStart")
    assert f"max_examples to {integrity.MIN_EXAMPLES} or more" in text
    assert f"cognitive complexity at {cognitive.LIMIT} or below" in text


def test_the_review_rule_says_to_copy_the_token_and_to_review_again_after_a_fix(monkeypatch):
    monkeypatch.setenv(review_gate.SWITCH, "on")
    text = text_of("SessionStart")
    assert "copy its path:line or path:start-end token exactly as the reviewer wrote it" in text
    assert "then `: accepted: why` or `: rejected: why`" in text
    assert "after fixing accepted findings, run design-reviewer once more: two reviews at most." in text


def test_the_session_primer_forbids_a_pytest_failure_that_passed_before():
    assert "the stop reruns your tests: none that passed may fail now" in text_of("SessionStart")


def test_the_primer_names_the_frequent_findings_and_the_coverage_of_added_lines():
    text = text_of("SubagentStart")
    assert "datetime.now(UTC)" in text
    assert "a boolean parameter is keyword-only" in text
    assert "merge similar tests with parametrize" in text
    assert "Every source line you add runs in a test" in text


def test_the_primer_leaves_lint_to_the_hook_and_spares_test_runs():
    text = text_of("SubagentStart")
    assert "skip your own ruff and formatter runs" in text
    assert "Run pytest when you need its answer" in text
