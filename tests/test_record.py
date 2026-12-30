import pytest

from social_agent.model import ModelCall
from social_agent.record import Recorder
from social_agent.store import Store

CALL = ModelCall(model="tiny", prompt="Q", answer="A", tokens_in=3, tokens_out=1, seconds=0.5)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def test_a_step_holds_what_went_in_what_came_out_and_what_was_sent(store):
    run = store.new_run("x")
    record = Recorder(store, run.id)
    with record.step(
        "Search", "search and reading", "The idea needs a source", {"q": "agents"}
    ) as s:
        record.add_call(CALL)
        s.sent("google.com", "agents")
        s.output = ["one result"]
    [step] = store.steps(run.id)
    assert (step.name, step.why, step.input) == (
        "Search",
        "The idea needs a source",
        {"q": "agents"},
    )
    assert (step.output, step.calls, step.error) == (["one result"], [CALL], "")
    assert step.sent == [{"site": "google.com", "words": "agents"}]
    assert step.ended >= step.started


def test_a_step_is_visible_while_it_runs(store):
    run = store.new_run("x")
    with Recorder(store, run.id).step("Write", "AI model"):
        [step] = store.steps(run.id)
        assert step.ended is None


def test_a_failed_step_keeps_its_error_and_raises_it(store):
    run = store.new_run("x")
    record = Recorder(store, run.id)

    def fail():
        with record.step("Write", "AI model") as s:
            s.output = "half"
            raise ValueError("no luck")

    with pytest.raises(ValueError, match="no luck"):
        fail()
    [step] = store.steps(run.id)
    assert (step.output, step.error) == ("half", "no luck")


def test_steps_are_numbered_and_reported_as_they_end(store):
    run, seen = store.new_run("x"), []
    record = Recorder(store, run.id, seen.append)
    for name in ("One", "Two"):
        with record.step(name, "plain code"):
            pass
    assert [(s.number, s.name) for s in seen] == [(1, "One"), (2, "Two")]


def test_a_call_outside_a_step_is_not_lost_silently(store):
    with pytest.raises(RuntimeError):
        Recorder(store, store.new_run("x").id).add_call(CALL)
