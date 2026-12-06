import pytest

from quality_gates import running, state
from quality_gates.state import Session

NOW = 1_000_000.0


def test_a_seen_subagent_is_working_until_it_ends():
    record = Session()
    running.seen(record, "a1", now=NOW)
    assert running.any_working(record, now=NOW)
    running.ended(record, "a1")
    assert not running.any_working(record, now=NOW)


def test_an_entry_older_than_the_stale_limit_is_not_working_and_is_dropped():
    record = Session()
    running.seen(record, "a1", now=NOW - running.STALE_SECONDS - 1)
    assert not running.any_working(record, now=NOW)
    assert record.working == {}


@pytest.mark.parametrize("agent", [state.MAIN, ""])
def test_the_main_chat_and_an_empty_agent_id_are_never_tracked(agent: str):
    record = Session()
    running.seen(record, agent, now=NOW)
    assert record.working == {}
    assert not running.any_working(record, now=NOW)


def test_ended_of_an_unknown_agent_leaves_the_record_as_it_was():
    record = Session()
    running.seen(record, "a1", now=NOW)
    before = dict(record.working)
    running.ended(record, "a2")
    assert record.working == before


def test_one_ended_agent_does_not_end_the_other():
    record = Session()
    running.seen(record, "a1", now=NOW)
    running.seen(record, "a2", now=NOW)
    running.ended(record, "a1")
    assert running.any_working(record, now=NOW)
    assert record.working == {"a2": NOW}
