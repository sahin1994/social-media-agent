"""Work on runs in the background, so that the screens stay free."""

import logging
from collections.abc import Callable
from threading import Lock, Thread
from typing import Any

from social_agent.graph import Agent, Stopped
from social_agent.profile import Profile
from social_agent.review import ReplyError
from social_agent.store import Busy, NoRun
from social_agent.suggest import Request

QUICK = 0.4  # seconds. Most decisions of the person are done by then


class Worker:
    def __init__(self, build: Callable[[], Agent]):
        self._build, self._lock = build, Lock()
        self._jobs: dict[str, tuple[Agent, Thread]] = {}
        self._suggesting: dict[str, tuple[Agent, Thread]] = {}

    def suggest(self, run_id: str, request: Request, wait: float = 0.05) -> None:
        """Write a suggestion next to the post. An older one that is not ready ends."""
        self.end_suggestion(run_id)
        with self._lock:
            if run_id in self._jobs:
                raise Busy("The agent is working on this post now")
            agent = self._build()
            thread = Thread(target=self._suggest, args=(run_id, agent, request), daemon=True)
            self._suggesting[run_id] = agent, thread
            thread.start()
        thread.join(wait)

    def _suggest(self, run_id: str, agent: Agent, request: Request) -> None:
        try:
            agent.suggest(run_id, request)
        except (ReplyError, NoRun):
            pass  # the post changed in the moment between the question and now
        except Exception as e:
            logging.getLogger(__name__).exception("The suggestion for %s failed", run_id)
            if self._is_newest(run_id, agent) and (kept := agent.suggestion(run_id)):
                agent.store.keep_suggestion(run_id, kept.cut_off(f"Something went wrong: {e}"))
        finally:
            agent.close()
            with self._lock:
                if self._is_newest(run_id, agent):
                    del self._suggesting[run_id]

    def _is_newest(self, run_id: str, agent: Agent) -> bool:
        return self._suggesting.get(run_id, (None,))[0] is agent

    def is_suggesting(self, run_id: str) -> bool:
        return run_id in self._suggesting

    def end_suggestion(self, run_id: str) -> None:
        """The person goes on. What was written so far can still be used."""
        with self._lock:
            job = self._suggesting.pop(run_id, None)
        if job:
            agent = job[0]
            agent.stop()
            kept = agent.suggestion(run_id)
            agent.store.keep_suggestion(run_id, kept.cut_off("") if kept and kept.changes else None)

    def run(self, run_id: str, reply: dict[str, Any] | None = None, wait: float = QUICK) -> None:
        """Start or carry on, and come back after `wait` seconds or when it is done."""
        self.end_suggestion(run_id)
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
        for agent, _ in [*self._jobs.values(), *self._suggesting.values()]:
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
        for run_id in list(self._suggesting):
            self.end_suggestion(run_id)
        jobs = list(self._jobs.values())
        for agent, _ in jobs:
            agent.stop()
        for _, thread in jobs:
            thread.join(3)
