"""Search the web slowly, never twice for the same words, and never with a private name."""

import time
from collections.abc import Callable, Sequence
from threading import Lock
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from social_agent import searxng
from social_agent.profile import PrivateName, find_names
from social_agent.store import Store

PER_HOUR = 30  # Google began refusing after about 60 in half an hour
SECONDS_APART = 5
KEEP_SECONDS = 24 * 3600
MAX_WORDS = 300  # characters


class Result(BaseModel):
    title: str
    url: str
    snippet: str = ""


class Found(BaseModel):
    results: list[Result]
    engine: str
    note: str = ""


class SearchBlocked(Exception):
    """The search did not work. This says nothing about what is on the web."""


class SearchOff(SearchBlocked):
    """No search can work now, and nothing was sent."""


class Engine(Protocol):
    name: str
    site: str

    def is_ready(self) -> bool: ...

    def search(self, query: str) -> list[Result]: ...


class Search:
    def __init__(
        self,
        store: Store,
        engines: Sequence[Engine],
        private_names: Sequence[str] = (),
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._store, self._engines, self.private_names = store, engines, private_names
        self._one_at_a_time = Lock()  # or two runs would not see each other's searches
        self._clock, self._sleep = clock, sleep
        self._refused: dict[str, tuple[float, str]] = {}  # when, and with which words

    def run(
        self,
        run_id: str,
        query: str,
        limit: int,
        sent: Callable[[str, str], None] = lambda site, words: None,
    ) -> Found:
        """`limit` is for all searches of this post. `sent` hears about every request."""
        query = " ".join(query.split())
        if names := find_names(query, self.private_names):
            raise PrivateName(names)
        with self._one_at_a_time:
            return self._run(run_id, query[:MAX_WORDS], limit, sent)

    @property
    def engine_names(self) -> list[str]:
        return [e.name for e in self._engines]

    def _run(self, run_id: str, query: str, limit: int, sent: Callable[[str, str], None]) -> Found:
        now, key = self._clock(), query.lower()
        if saved := self._store.saved_search(key, now - KEEP_SECONDS):
            engine, results = saved
            return Found(results=results, engine=engine, note="A saved result, nothing was sent")
        ready = [e for e in self._engines if e.is_ready()]
        if not ready:
            raise SearchOff("The search service is not running")
        self._keep_to_limits(run_id, limit, now)

        # An engine that refused gets an hour of rest, if another one can be asked
        resting = [e for e in ready if self._refused.get(e.name, (0, ""))[0] > now - 3600]
        if len(resting) < len(ready):
            ready = [e for e in ready if e not in resting]
        else:
            resting = []
        problems = [self._refused[e.name][1] for e in resting]
        for engine in ready:
            if names := find_names(query, self.private_names):  # added while it waited
                raise PrivateName(names)
            sent(engine.site, query)
            try:
                results = engine.search(query)
            except SearchBlocked as e:
                problems.append(str(e))
                self._refused[engine.name] = (now, str(e))
                continue
            if results:
                self._save(run_id, key, engine.name, results)
                note = f"{'; '.join(problems)}, so {engine.name} was used" if problems else ""
                return Found(results=results, engine=engine.name, note=note)
        if problems:
            self._save(run_id, key, "", [])
            raise SearchBlocked("; ".join(problems))
        self._save(run_id, key, ready[-1].name, [])
        return Found(results=[], engine=ready[-1].name)

    def _keep_to_limits(self, run_id: str, limit: int, now: float) -> None:
        if len(self._store.search_times(0, run_id)) >= limit:
            raise SearchBlocked(f"The limit of {limit} searches for this step was reached")
        times = self._store.search_times(now - 3600)
        if len(times) >= PER_HOUR:
            wait = round((times[0] + 3600 - now) / 60) or 1
            raise SearchBlocked(
                f"The limit of {PER_HOUR} searches an hour was reached. Try again in {wait} minutes"
            )
        if times and (wait := times[-1] + SECONDS_APART - now) > 0:
            self._sleep(wait)

    def _save(self, run_id: str, key: str, engine: str, results: list[Result]) -> None:
        kept = [r.model_dump() for r in results]
        self._store.save_search(run_id, key, engine, kept, self._clock())


class SearxngEngine:
    """One engine, asked through the search service on this computer."""

    def __init__(self, name: str, engine: str, client: httpx.Client | None = None):
        self.name, self.site = name, f"{name.lower()}.com"
        self._engine = engine
        self._client = client or httpx.Client(timeout=20, trust_env=False)

    def is_ready(self) -> bool:
        return searxng.is_running()

    def search(self, query: str) -> list[Result]:
        asked = {"q": query, "engines": self._engine, "format": "json"}
        try:
            reply = self._client.get(f"{searxng.ADDRESS}/search", params=asked)
        except httpx.TimeoutException as e:
            raise SearchBlocked(f"{self.name} was too slow") from e
        except httpx.HTTPError as e:
            raise SearchBlocked("The search service is not running") from e
        data = _data(reply, self.name)
        results = _results(data)
        if not results and (refused := data.get("unresponsive_engines")):
            raise SearchBlocked(f"{self.name} refused ({refused[0][-1]})")
        return results


class TavilyEngine:
    """A paid service with a free amount. Only used with the person's own key."""

    name, site = "Tavily", "tavily.com"

    def __init__(self, key: str, client: httpx.Client | None = None):
        self._key = key
        self._client = client or httpx.Client(timeout=20)

    def is_ready(self) -> bool:
        return True

    def search(self, query: str) -> list[Result]:
        try:
            reply = self._client.post(
                "https://api.tavily.com/search",
                json={"query": query, "max_results": 10},
                headers={"Authorization": f"Bearer {self._key}"},
            )
        except httpx.HTTPError as e:
            raise SearchBlocked("Tavily could not be reached") from e
        return _results(_data(reply, self.name))


def _data(reply: httpx.Response, name: str) -> dict:
    if reply.is_error:
        raise SearchBlocked(f"{name} refused ({reply.status_code})")
    try:
        data = reply.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise SearchBlocked(f"The answer of {name} could not be read")
    return data


def _results(data: dict) -> list[Result]:
    found: dict[str, Result] = {}
    for item in data.get("results") or []:
        try:
            url = str(item["url"])
            title, snippet = item.get("title") or url, item.get("content") or ""
            result = Result(title=title, url=url, snippet=snippet)
        except (KeyError, TypeError, AttributeError, ValidationError):
            continue
        if url.startswith(("https://", "http://")):
            found.setdefault(url, result)
    return list(found.values())[:10]
