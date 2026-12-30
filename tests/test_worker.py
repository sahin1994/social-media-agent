"""Runs work in the background, and the screens can watch and stop them."""

import threading

import pytest
from test_graph import ANSWERS, STUDY, Brain, build  # noqa: F401

from social_agent.profile import Profile
from social_agent.store import Busy
from social_agent.worker import Worker


class Slow(Brain):
    """Waits in the middle of writing the draft until the test lets it go on."""

    on_text = None

    def __init__(self):
        super().__init__()
        self.reached, self.free = threading.Event(), threading.Event()

    def draft(self, prompt):
        self.on_text('{"body": "Half a')
        self.reached.set()
        assert self.free.wait(5)
        self.on_text('{"body": "Half a sentence')
        return super().draft(prompt)


@pytest.fixture
def slow(build):  # noqa: F811
    """A run that stands in the middle of its draft."""
    brain = Slow()
    reader = build(brain)
    run, _ = reader.start("Agents", [STUDY])
    worker = Worker(lambda: build(brain))
    worker.run(run, ANSWERS, wait=0)
    assert brain.reached.wait(5)
    yield worker, reader, run, brain
    brain.free.set()
    worker.wait(run)


def test_a_run_works_in_the_background_and_shows_its_text(slow):
    worker, reader, run, brain = slow
    assert worker.is_working(run)
    assert worker.live(run) == '{"body": "Half a'
    assert reader.look(run)["doing"] == "running"
    brain.free.set()
    worker.wait(run)
    assert not worker.is_working(run)
    assert worker.live(run) == ""
    assert reader.look(run)["wants"] == "review"


def test_a_second_click_is_refused(slow):
    worker, _, run, _ = slow
    with pytest.raises(Busy):
        worker.run(run, ANSWERS)


def test_stop_reaches_the_running_step(slow):
    worker, reader, run, brain = slow
    worker.stop(run)
    brain.free.set()
    worker.wait(run)
    seen = reader.look(run)
    assert (seen["doing"], seen["run"]["note"]) == ("stopped", "You stopped it")


def test_stopping_what_does_not_run_here_is_told(slow):
    worker, *_ = slow
    with pytest.raises(Busy):
        worker.stop("99")


def test_the_end_of_the_program_stops_all_runs(slow):
    worker, reader, run, brain = slow
    brain.free.set()
    worker.close()
    assert reader.look(run)["doing"] != "running"


def test_an_error_nobody_expected_is_kept_in_the_run(build, caplog):  # noqa: F811
    brain = Brain()
    brain.questions = lambda _: 1 / 0
    reader = build(brain)
    run = reader.new("Agents", [STUDY])
    worker = Worker(lambda: build(brain))
    worker.run(run)
    worker.wait(run)
    seen = reader.look(run)
    assert seen["doing"] == "stopped"
    assert "division by zero" in seen["run"]["note"]


def test_a_reply_that_came_too_late_is_told(build):  # noqa: F811
    reader = build(Brain())
    run, _ = reader.start("Agents", [STUDY])
    worker = Worker(lambda: build(Brain()))
    with reader.store.hold(run), pytest.raises(Busy):
        worker.run(run, ANSWERS)


def test_a_new_private_name_reaches_a_run_that_is_working(slow):
    worker, _, run, _ = slow
    worker.use(Profile(never_mention=["Acme"]))
    assert worker._agent(run).profile.never_mention == ["Acme"]
