"""The person can pause and stop a run, and nothing that was finished is lost."""

import subprocess
import sys

import pytest

from social_agent.graph import Agent, Stopped
from social_agent.profile import Profile
from social_agent.search import Search
from social_agent.store import Busy, Store
from social_agent.web import open_client
from tests.test_graph import SEARCH, STUDY, Brain, Engine, build  # noqa: F401


class Writer(Brain):
    """Shows its text while it writes, like the real model."""

    on_text = None
    at = None  # what happens while the draft is written

    def draft(self, prompt):
        for text in ("", '{"openings": ["Agents'):
            self.on_text(text)
            if text and self.at:
                self.at()
        return super().draft(prompt)


def names(agent, run):
    return [s.name for s in agent.store.steps(run)]


def test_a_paused_run_ends_after_the_step_and_goes_on(build):  # noqa: F811
    brain = Writer()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    brain.at = agent.pause
    with pytest.raises(Stopped, match="Paused"):
        agent.go_on(run, {"answers": ["I saw it last week."]})
    assert names(agent, run)[-1] == "Write the draft"
    assert agent.store.steps(run)[-1].error == ""
    assert agent.store.run(run).note == "Paused"
    assert agent.go_on(run).kind == "review"
    assert names(agent, run).count("Write the draft") == 1


def test_a_stopped_run_ends_in_the_middle_of_an_answer(build):  # noqa: F811
    brain = Writer()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])

    def stop():
        assert agent.live == '{"openings": ["Agents'
        agent.stop()
        brain.on_text("more")

    brain.at = stop
    with pytest.raises(Stopped, match="You stopped it"):
        agent.go_on(run, {"answers": ["I saw it last week."]})
    assert agent.live == ""
    assert agent.store.steps(run)[-1].error == "You stopped it"
    brain.at = None
    assert agent.go_on(run).kind == "review"
    assert agent.store.run(run).note == ""


def test_nothing_is_sent_after_a_stop(build):  # noqa: F811
    engine = Engine([STUDY])
    brain = Brain([SEARCH])
    agent = build(brain, engine)
    decide = brain.action

    def stop_first(prompt):
        agent.stop()
        return decide(prompt)

    brain.action = stop_first
    with pytest.raises(Stopped):
        agent.start("Agents")
    assert engine.asked == []


def test_a_run_is_worked_on_in_one_place_only(build):  # noqa: F811
    agent = build(Brain())
    run = agent.new("Agents", [STUDY], [])
    with agent.store.hold(run):
        assert agent.store.is_held(run)
        with pytest.raises(Busy):
            agent.go_on(run)
        with pytest.raises(Busy):
            agent.delete(run)
    assert not agent.store.is_held(run)
    assert agent.go_on(run).kind == "answers"


def test_the_lock_of_a_program_that_ended_is_free(tmp_path):
    code = f"""
import os
from pathlib import Path
from social_agent.store import Store
store = Store(Path({str(tmp_path / "x.db")!r}))
store.hold(store.new_run("x").id).__enter__()
os._exit(1)
"""
    subprocess.run([sys.executable, "-c", code], check=False)
    store = Store(tmp_path / "x.db")
    assert not store.is_held("1")
    with store.hold("1"):
        pass


def test_a_run_goes_on_after_the_program_was_closed(tmp_path):
    store = Store(tmp_path / "agent.db")

    def agent(brain):
        return Agent(store, brain, Search(store, []), open_client(), Profile())

    first = agent(Brain())
    run = first.new("Agents", [], [])
    first.close()
    assert agent(Brain()).go_on(run).kind == "answers"


def test_a_stop_before_the_work_began_counts_too(build):  # noqa: F811
    agent = build(Brain())
    run = agent.new("Agents", [], [])
    agent.stop()
    with pytest.raises(Stopped, match="You stopped it"):
        agent.go_on(run)
    assert agent.store.steps(run) == []
    assert agent.go_on(run).kind == "answers"  # it counts once
