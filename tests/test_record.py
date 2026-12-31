import pytest

from social_agent.model import ModelCall
from social_agent.record import Recorder, about
from social_agent.store import SavedStep, Store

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


def test_a_step_is_described_in_plain_words():
    def step(name, output, input=None, ended=1.0):
        return SavedStep(
            number=1, name=name, kind="plain code", why="", sent=[], error="",
            input=input, output=output, calls=[], started=0, ended=ended,
        )  # fmt: skip

    chosen = {"tool": "search_web", "query": "agent tests", "results": [], "problem": ""}
    assert about(step("Decide what to do", chosen)) == "Search for: agent tests"
    chosen = {"tool": "read_pages", "query": "", "results": [2, 6, 9], "problem": ""}
    assert about(step("Decide what to do", chosen)) == "Read results 2, 6, 9"
    chosen = {"tool": "finish", "query": "", "results": [], "problem": ""}
    assert about(step("Decide what to do", chosen)) == "Enough is known"
    opened = {"read": ["A study"], "blocked": ["x.com: A robot check", "y.com: Gone"]}
    assert about(step("Open pages", opened)) == "1 page read, 2 not possible"
    assert about(step("Take notes", {"notes": [1]}, "A study")) == "1 note from A study"
    decided = {"do": "settle", "claim": 3, "how": "guess"}
    assert about(step("Your decision", None, decided)) == "Settled claim 3: guess"
    assert about(step("Your decision", None, {"do": "approve"})) == "Approved the text"
    assert about(step("Change the draft", {"text": "New"}, "Shorter")) == "You asked: Shorter"
    asked = {"how": "ask", "ask": "Less sure"}
    assert about(step("Suggest a change", [], asked)) == "You asked: Less sure"
    assert about(step("Suggest a change", [], {"how": "view"})) == "Make it your view"
    seen = about(step("Check a suggestion", {"state": "fits"}, "It broke."))
    assert seen == "Fits: It broke."
    taken = {"do": "accept", "picks": [[0, 1]]}
    assert about(step("Your decision", None, taken)) == "Took 1 suggestion"
    assert about(step("Take notes", None, "A study", ended=None)) == ""
