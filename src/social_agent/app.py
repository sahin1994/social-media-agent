"""The web app: a small server for the screens, only for this computer."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock, Thread
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from social_agent import searxng, today
from social_agent.build import Kit
from social_agent.graph import Agent
from social_agent.profile import Profile, ProfileError, WrongProfile, change_profile, load_profile
from social_agent.record import about
from social_agent.review import ReplyError
from social_agent.store import Busy, NoRun, SavedStep
from social_agent.suggest import Request as SuggestionRequest
from social_agent.suggest import Suggestion
from social_agent.worker import Worker
from social_agent.writing import MAX_CHARS

SCREENS = Path(__file__).parent / "ui_dist"
_NOT_BUILT = """<!doctype html><title>Not built yet</title><p>The screens are not built yet. Run
<code>npm --prefix ui ci</code> and <code>npm --prefix ui run build</code>, then start again."""
_HEADERS = {
    "content-security-policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}
_STATUS = {ReplyError: 422, WrongProfile: 422, Busy: 409, NoRun: 404, ProfileError: 500}


class NewPost(BaseModel):
    idea: str = ""
    links: list[str] = []
    own_links: list[str] = []
    own_idea: bool = True


class NewSearch(BaseModel):
    again: bool = False  # the person asked for it. Otherwise one a day is enough


class Started(BaseModel):
    idea: str = ""


class TurnedDown(BaseModel):
    turned_down: bool


class Answers(BaseModel):
    answers: list[str]


class Switch(BaseModel):
    on: bool


class Guard:
    """Only the own page may ask. A website open in the same browser must not reach the agent."""

    def __init__(self, app: ASGIApp, port: int):
        self._app = app
        self._hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        is_api = scope["path"].startswith("/api/")

        async def send_safely(message: Message) -> None:
            if message["type"] == "http.response.start":
                more = _HEADERS | ({"cache-control": "no-store"} if is_api else {})
                message["headers"] = [
                    *message["headers"], *((k.encode(), v.encode()) for k, v in more.items()),
                ]  # fmt: skip
            await send(message)

        refused = self._refused(scope, is_api)
        await (refused or self._app)(scope, receive, send_safely)

    def _refused(self, scope: Scope, is_api: bool) -> JSONResponse | None:
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        if host not in self._hosts:  # another name can point to this computer too
            return _problem("Open the app as http://127.0.0.1 or http://localhost", 400)
        origin = headers.get("origin", f"http://{host}")
        from_here = headers.get("sec-fetch-site", "none") in ("none", "same-origin")
        if is_api and (origin != f"http://{host}" or not from_here):
            return _problem("Only the app itself can do this", 403)
        return None


class SearchService:
    """Starting can take minutes the first time, so it happens in the background."""

    def __init__(self, folder: Path):
        self._folder, self._lock = folder, Lock()
        self.busy, self.problem = False, ""

    def turn(self, on: bool) -> None:
        with self._lock:
            if self.busy:
                return
            self.busy, self.problem = True, ""
        thread = Thread(target=self._turn, args=(on,), daemon=True)
        thread.start()
        thread.join(0.4)

    def _turn(self, on: bool) -> None:
        try:
            if on:
                searxng.start(self._folder)
            else:
                searxng.stop()
        except (searxng.SearxngError, OSError) as e:
            self.problem = str(e)
        finally:
            self.busy = False


def create_app(kit: Kit, port: int, screens: Path = SCREENS) -> FastAPI:
    worker, service = Worker(kit.agent), SearchService(kit.folder)
    profile_file = kit.folder / "profile.json"
    reader = Reader(kit)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(worker.close)
        reader.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.is_closing = lambda: False  # an open page must not hold back the end
    app.add_middleware(Guard, port=port)
    for kind, status in _STATUS.items():
        app.add_exception_handler(kind, _explain(status))
    app.add_exception_handler(RequestValidationError, _explain(422, "This request is not complete"))
    app.add_exception_handler(HTTPException, _explain(404, "There is nothing at this address"))

    # The computer

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return {
            "model": {
                "name": kit.model_name, "problem": kit.model_problem(), "tested": kit.is_tested,
            },
            "search": {
                "on": searxng.is_running(), "busy": service.busy, "problem": service.problem,
                "engines": kit.search.engine_names,
            },
            "memory_gb": round(memory / 2**30),
            "max_chars": MAX_CHARS,
            "folder": str(kit.folder),
        }  # fmt: skip

    @app.post("/api/search")
    def turn_search(switch: Switch) -> dict[str, Any]:
        service.turn(switch.on)
        return {"busy": service.busy, "problem": service.problem}

    @app.get("/api/profile")
    def profile() -> Profile:
        return load_profile(profile_file)

    @app.put("/api/profile")
    def change(changes: dict[str, Any]) -> Profile:
        """Only the parts that are named are changed. `was` is what the window showed before."""
        was = changes.pop("was", None)
        new = change_profile(profile_file, changes, was if isinstance(was, dict) else None)
        kit.search.private_names = new.never_mention
        worker.use(new)
        return new

    # Topics

    @app.get("/api/today")
    def topics() -> dict[str, Any]:
        seen = today.overview(reader.agent())
        if seen["search"] and worker.is_working(seen["search"]["id"]):  # before it has its lock
            seen["search"]["doing"] = "running"
        return seen

    @app.post("/api/today")
    def find_topics(wanted: NewSearch) -> dict[str, Any]:
        id, is_new = today.begin(reader.agent(), wanted.again)
        if is_new:
            worker.run(id, wait=0.05)
        return topics()

    @app.post("/api/topics/{id}/start")
    def start(id: int, given: Started) -> dict[str, Any]:
        post = today.start(reader.agent(), id, given.idea)
        if not kit.store.steps(post) and not worker.is_working(post):
            worker.run(post, wait=0.05)
        return look(post)

    @app.put("/api/topics/{id}")
    def turn_down(id: int, given: TurnedDown) -> dict[str, Any]:
        today.turn_down(reader.agent(), id, given.turned_down)
        return topics()

    @app.post("/api/repeats")
    def repeats(given: Started) -> list[dict[str, Any]]:
        return today.repeats(reader.agent(), given.idea)

    # Posts

    @app.get("/api/posts")
    def posts() -> list[dict[str, Any]]:
        agent = reader.agent()
        return [{**run.model_dump(), "doing": agent.doing(run.id)} for run in kit.store.runs()]

    @app.post("/api/posts")
    def new(post: NewPost) -> dict[str, Any]:
        agent = reader.agent()
        id = agent.new(post.idea, post.links, post.own_links, post.own_idea)
        worker.run(id, wait=0.05)
        return look(id)

    @app.get("/api/posts/{id}")
    def look(id: str) -> dict[str, Any]:
        working = worker.is_working(id)  # before it has its lock
        writing = worker.is_suggesting(id)
        seen = reader.agent().look(id)
        if seen["suggestion"] and not writing:
            suggestion = Suggestion(**seen["suggestion"]).cut_off(
                "It was cut off when the app was closed"
            )
            seen["suggestion"] = suggestion.model_dump(mode="json")
        return {**seen, "doing": "running"} if working and worker.is_working(id) else seen

    @app.delete("/api/posts/{id}")
    def delete(id: str) -> dict[str, Any]:
        worker.end_suggestion(id)
        reader.agent().delete(id)
        return {}

    @app.put("/api/posts/{id}/answers")
    def keep_answers(id: str, given: Answers) -> dict[str, Any]:
        kit.store.keep_answers(kit.store.run(id).id, given.answers)
        return {}

    @app.post("/api/posts/{id}/reply")
    def reply(id: str, given: dict[str, Any]) -> dict[str, Any]:
        reader.agent().check_reply(id, given)
        worker.run(id, given)
        return look(id)

    @app.post("/api/posts/{id}/suggest")
    def suggest(id: str, given: SuggestionRequest) -> dict[str, Any]:
        reader.agent().check_suggestion(id, given)
        worker.suggest(id, given)
        return look(id)

    @app.delete("/api/posts/{id}/suggest")
    def drop(id: str, change: int | None = None) -> dict[str, Any]:
        worker.end_suggestion(id)
        reader.agent().drop(id, change)
        return look(id)

    @app.get("/api/posts/{id}/versions/{number}")
    def version(id: str, number: int) -> dict[str, Any]:
        return reader.agent().look_at_version(id, number)

    @app.post("/api/posts/{id}/continue")
    def go_on(id: str) -> dict[str, Any]:
        agent = reader.agent()
        if agent.doing(id) == "running":
            raise Busy("The agent is working on this post now")
        worker.run(id)
        return look(id)

    @app.post("/api/posts/{id}/pause")
    def pause(id: str) -> dict[str, Any]:
        worker.pause(kit.store.run(id).id)
        return {}

    @app.post("/api/posts/{id}/stop")
    def stop(id: str) -> dict[str, Any]:
        worker.stop(kit.store.run(id).id)
        return {}

    @app.post("/api/posts/{id}/published")
    def published(id: str) -> dict[str, Any]:
        reader.agent().published(id)
        return look(id)

    # What the agent did

    def is_running(id: str) -> bool:
        return worker.is_working(id) or worker.is_suggesting(id) or kit.store.is_held(id)

    def seen_steps(id: str) -> list[SavedStep]:
        """A step that never ended is only alive if it is the last one of a working run. Only the
        places of a search for topics are read at the same time."""
        run = kit.store.run(id)
        run_id = run.id
        running = is_running(run_id)
        found = kit.store.steps(run_id)
        alive = len(found) if run.kind == "topics" else 1
        for s in found[:-alive] if running else found:
            if s.ended is None:
                s.ended, s.error = s.started, "It was cut off when the app was closed"
        return found

    @app.get("/api/posts/{id}/steps")
    def steps(id: str) -> list[dict[str, Any]]:
        kept = {"number", "name", "kind", "why", "error", "started", "ended", "sent"}
        return [
            {**s.model_dump(include=kept), "about": about(s), "calls": len(s.calls)}
            for s in seen_steps(id)
        ]

    @app.get("/api/posts/{id}/steps/{number}")
    def step(id: str, number: int) -> dict[str, Any]:
        for found in seen_steps(id):
            if found.number == number:
                return found.model_dump()
        raise NoRun(f"{id}, step {number}")

    @app.get("/api/posts/{id}/live")
    async def live(id: str) -> StreamingResponse:
        run_id = (await run_in_threadpool(kit.store.run, id)).id

        def now() -> dict[str, Any]:
            return {
                "running": is_running(run_id),
                "change": kit.store.last_change(run_id),
                "text": worker.live(run_id),
            }

        async def events() -> AsyncIterator[str]:
            """One event for each change. The last one says that nothing runs any more."""
            last: dict[str, Any] = {}
            while last.get("running", True):
                seen = await run_in_threadpool(now)
                if seen != last:
                    last = seen
                    yield f"data: {json.dumps(seen)}\n\n"
                if app.state.is_closing():
                    return
                await asyncio.sleep(0.2)

        return StreamingResponse(events(), media_type="text/event-stream")

    # The screens

    if (screens / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=screens / "assets"))

    @app.get("/api/{rest:path}")
    def nothing(rest: str) -> None:
        raise HTTPException(404)

    @app.get("/{rest:path}")
    def page(rest: str) -> Any:
        # Every address gives the same page. The page itself decides what to show.
        file = screens / "index.html"
        return FileResponse(file) if file.is_file() else HTMLResponse(_NOT_BUILT)

    return app


class Reader:
    """One agent that only looks. Its profile is always the newest."""

    def __init__(self, kit: Kit):
        self._kit, self._lock = kit, Lock()
        self._agent: Agent | None = None

    def agent(self) -> Agent:
        with self._lock:
            self._agent = self._agent or self._kit.agent()
        self._agent.profile = load_profile(self._kit.folder / "profile.json")
        return self._agent

    def close(self) -> None:
        if self._agent:
            self._agent.close()


def _problem(text: str, status: int) -> JSONResponse:
    return JSONResponse({"problem": text}, status)


def _explain(status: int, text: str = "") -> Any:
    def answer(_: Request, error: Exception) -> JSONResponse:
        return _problem(text or str(error), status)

    return answer
