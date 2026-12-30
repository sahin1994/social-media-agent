"""Work on runs in the background, so that the screens stay free."""

import logging
from collections.abc import Callable
from threading import Lock, Thread
from typing import Any

from social_agent.graph import Agent, Stopped
from social_agent.profile import Profile
from social_agent.review import ReplyError
from social_agent.store import Busy, NoRun

QUICK = 0.4  # seconds. Most decisions of the person are done by then


class Worker:
    def __init__(self, build: Callable[[], Agent]):
        self._build, self._lock = build, Lock()
        self._jobs: dict[str, tuple[Agent, Thread]] = {}

    def run(self, run_id: str, reply: dict[str, Any] | None = None, wait: float = QUICK) -> None:
        """Start or carry on, and come back after `wait` seconds or when it is done."""
        with self._lock:
            if run_id in self._jobs:
                raise Busy("The agent is working on this post now")
            agent = self._build()
            refused: list[Exception] = []
            job = (run_id, agent, reply, refused)
            thread = Thread(target=self._work, args=job, daemon=True)
            self._jobs[run_id] = agent, thread
            thread.start()
        thread.join(wait)
        if refused:
            raise refused[0]

    def _work(
        self, run_id: str, agent: Agent, reply: dict[str, Any] | None, refused: list[Exception]
    ) -> None:
        try:
            agent.go_on(run_id, reply)
        except Stopped:
            pass  # the reason is saved in the run
        except (ReplyError, Busy, NoRun) as e:
            refused.append(e)  # another window was faster
        except Exception as e:
            logging.getLogger(__name__).exception("Run %s ended with an error", run_id)
            state = agent.store.run(run_id).state
            agent.store.set_state(run_id, state, f"Something went wrong: {e}")
        finally:
            agent.close()
            with self._lock:
                del self._jobs[run_id]

    def is_working(self, run_id: str) -> bool:
        return run_id in self._jobs

    def live(self, run_id: str) -> str:
        """What the model is writing now."""
        job = self._jobs.get(run_id)
        return job[0].live if job else ""

    def use(self, profile: Profile) -> None:
        """A new private name counts at once, also for runs that are working."""
        for agent, _ in list(self._jobs.values()):
            agent.profile = profile

    def pause(self, run_id: str) -> None:
        self._agent(run_id).pause()

    def stop(self, run_id: str) -> None:
        self._agent(run_id).stop()

    def _agent(self, run_id: str) -> Agent:
        job = self._jobs.get(run_id)
        if not job:
            raise Busy("The agent is not working on this post here")
        return job[0]

    def wait(self, run_id: str, seconds: float = 10) -> None:
        if job := self._jobs.get(run_id):
            job[1].join(seconds)

    def close(self) -> None:
        """Stop everything. What was not finished can be carried on later."""
        jobs = list(self._jobs.values())
        for agent, _ in jobs:
            agent.stop()
        for _, thread in jobs:
            thread.join(3)
