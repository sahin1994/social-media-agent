"""The agent: from an idea to a post the person approved, one saved step after the other.

    open_pages -> take_notes -> decide <-> search_web
         ^                        |
         +------------------------+-> ask -> wait_for_answers -> write
         |                                         |               |
         +----------- (a source is added) ---------+               v
                                              review <-> list_claims -> check_next

check_next leads back to review. A suggestion is written next to all this: the run goes on
waiting for the person, and only what they take gets into the post.

The model only chooses its own actions in "decide". Everything else has a fixed order.
"""

import hashlib
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from secrets import token_hex
from threading import Lock
from typing import Any, Literal, NotRequired, TypedDict
from urllib.parse import urlsplit

import httpx
import langsmith
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel

from social_agent.check import Verdict
from social_agent.claims import Claim, check, list_claims, split_draft, with_context, words_of
from social_agent.model import Model, ModelError, ModelUnavailable
from social_agent.places import Item, read_place
from social_agent.profile import OldPost, Place, PrivateName, Profile, find_names
from social_agent.record import Kind, Recorder, Step
from social_agent.research import Action, Note, SourceNotes, Status, decide, read_all, take_notes
from social_agent.review import (
    Post,
    ReplyError,
    apply,
    check_shown,
    final_text,
    name_of,
    names_left,
    restored,
    sources_text,
    why_not,
)
from social_agent.search import Search, SearchBlocked, SearchOff
from social_agent.sources import Source
from social_agent.store import NoRun, SavedStep, State, Store, Version
from social_agent.suggest import (
    Request,
    Suggestion,
    check_request,
    check_version,
    claims_of,
    ways,
    write,
)
from social_agent.topics import best_matches, choose
from social_agent.web import SourceBlocked, check_address
from social_agent.writing import text_problems, work_of, write_draft, write_questions

# LangGraph brings a service that can send every prompt to a company. It stays off, even if
# the computer has it switched on for other programs.
langsmith.configure(enabled=False)

MAX_SEARCHES = 10  # for one post
FOR_RESEARCH = 6  # the other searches are kept for claims with no match
MAX_SOURCES = 5
MAX_PAGES = 12
MAX_TURNS = 10
MAX_IDEA = 2000  # characters
MAX_TITLE = 300
PLACES_AT_ONCE = 4
MAX_ANSWER = 3000
_SUGGEST = "Suggest a change"  # the name of the step
_NOT_WAITING = "The run is not waiting for you. Continue it first"


class Stopped(Exception):
    """The run could not go on now. Everything done so far is saved, so it can later."""


class _Halted(Exception):
    """The person paused or stopped the run."""


class Waiting(BaseModel):
    """The person's turn."""

    kind: Literal["answers", "review"]
    data: dict[str, Any]


class Page(TypedDict):
    id: str
    title: str
    url: str
    own: bool  # the person's own page or repo
    why: NotRequired[str]  # it was kept


class RunState(TypedDict, total=False):
    """Only small things. The texts of the sources are in the store."""

    run_id: str
    idea: str
    own_idea: bool
    to_open: list[Page]
    to_read: list[Page]
    kept: list[Page]
    notes: list[dict]
    opened: list[str]
    results: list[dict]
    searched: list[str]
    log: list[str]
    blocked: list[str]
    turns: int
    confused: int
    search_off: bool
    in_a_row: int  # searches since a page was opened
    action: dict | None
    questions: list[str]
    answers: list[str]
    problems: list[str]
    post: dict
    failed: bool


class Agent:
    def __init__(
        self,
        store: Store,
        model: Model,
        search: Search,
        web: httpx.Client,
        profile: Profile,
        on_step: Callable[[SavedStep], None] | None = None,
    ):
        self.store, self.model, self.profile = store, model, profile
        self._searcher, self._web, self._on_step = search, web, on_step
        db = sqlite3.connect(store.path, check_same_thread=False)
        db.execute("PRAGMA secure_delete=ON")
        self._saver = SqliteSaver(db)
        self._graph = self._build()
        self._halt: Literal["", "soon", "now"] = ""
        self._keeping = Lock()
        self.live = ""  # what the model is writing now

    def close(self) -> None:
        self._saver.conn.close()

    # What the person can do

    def start(
        self, idea: str, links: Sequence[str] = (), own_links: Sequence[str] = ()
    ) -> tuple[str, Waiting | None]:
        """The new run, and what it waits for."""
        run_id = self.new(idea, links, own_links)
        return run_id, self.go_on(run_id)

    def new(
        self,
        idea: str,
        links: Sequence[str] = (),
        own_links: Sequence[str] = (),
        own_idea: bool = True,
    ) -> str:
        """Save a run without working on it. Without an idea, the title of the first page is used.
        `own_idea` is False for a headline: it does not count as the person's words."""
        if not idea.strip() and not [*links, *own_links]:
            raise ReplyError("The idea is empty")
        _check_links([*links, *own_links], MAX_SOURCES)
        if len(idea) > MAX_IDEA:
            raise ReplyError(f"The idea is too long. At most {MAX_IDEA} characters can be used")
        own_links = list(dict.fromkeys(own_links))
        links = [link for link in dict.fromkeys(links) if link not in own_links]
        own_idea = own_idea and bool(idea.strip())
        return self.store.new_run(idea.strip(), links, own_links, own_idea).id

    def go_on(self, run_id: str, reply: dict[str, Any] | None = None) -> Waiting | None:
        """Answer what the run waits for, or carry on a run that was stopped."""
        run_id = self.store.run(run_id).id
        with self.store.hold(run_id):
            return self._go_on(run_id, reply)

    def _go_on(self, run_id: str, reply: dict[str, Any] | None) -> Waiting | None:
        run = self.store.run(run_id)
        if run.kind == "topics":
            if reply is not None:
                raise ReplyError(_NOT_WAITING)
            return self._search_topics(run_id)
        waiting = self.waiting(run_id)
        if waiting:
            if reply is None:
                return waiting
            self.check_reply(run_id, reply)  # nothing is saved if it cannot be used
            given: Any = Command(resume=reply)
        elif reply is not None:
            raise ReplyError(_NOT_WAITING)
        elif self._graph.get_state(_config(run_id)).values:
            given = None  # from the last finished step
        else:
            pages = [_page(u) for u in run.links] + [_page(u, own=True) for u in run.own_links]
            given = {
                "run_id": run_id, "idea": run.idea, "own_idea": run.own_idea, "to_open": pages,
            }  # fmt: skip
        if run.state != "failed":
            self.store.set_state(run_id, run.state)  # the note of the last stop is old now
        try:
            self._graph.invoke(given, _config(run_id), durability="sync")
        except (ModelError, _Halted) as e:
            self.store.set_state(run_id, self.store.run(run_id).state, str(e))
            raise Stopped(str(e)) from e
        finally:
            self._halt = ""
        return self.waiting(run_id)

    def pause(self) -> None:
        """Called from another thread. The current step is finished first."""
        self._halt = self._halt or "soon"

    def stop(self) -> None:
        """Called from another thread. The current step ends at the next word of the model.
        After this no suggestion is saved any more."""
        with self._keeping:
            self._halt = "now"

    def _stop_now(self) -> None:
        if self._halt == "now":
            raise _Halted("You stopped it")

    def _watch(self, text: str) -> None:
        self.live = text
        self._stop_now()

    def waiting(self, run_id: str) -> Waiting | None:
        found = self._graph.get_state(_config(run_id))
        if not found.interrupts:
            return None
        waiting = found.interrupts[0].value
        if waiting["kind"] == "review":  # a new private name counts at once
            data = self._shown(found.values, Post(**found.values["post"]))
            return Waiting(kind="review", data=data)
        return Waiting(**waiting)

    def doing(self, run_id: str) -> Literal["running", "waiting", "stopped", "done"]:
        run = self.store.run(run_id)
        if self.store.is_held(run.id):
            return "running"
        if self.waiting(run.id):
            return "waiting"
        return "done" if run.state in ("failed", "done") else "stopped"

    def look(self, run_id: str) -> dict[str, Any]:
        """Everything the screens show about a run, also while the agent works on it."""
        doing = self.doing(run_id)  # asked first: a run that ends meanwhile is still "running"
        run = self.store.run(run_id)
        found = self._graph.get_state(_config(run.id))
        state, waiting = found.values, found.interrupts
        return {
            "run": run.model_dump(),
            "doing": doing,
            "wants": waiting[0].value["kind"] if waiting and doing == "waiting" else "",
            "questions": state.get("questions", []),
            "answers": state.get("answers", []),
            "kept_answers": self.store.kept_answers(run.id),
            "sources": state.get("kept", []),
            "blocked": state.get("blocked", []),
            "post": self._shown(state, Post(**state["post"])) if state.get("post") else None,
            "suggestion": self.store.suggestion(run.id),
        }

    # Topics

    def _search_topics(self, run_id: str) -> None:
        state: RunState = {"run_id": run_id}
        self._to(state, "researching")
        try:
            end, note = self._find_topics(state)
        except _Halted as e:
            self._to(state, "researching", str(e))
            raise Stopped(str(e)) from e
        finally:
            self._halt = ""
        self._to(state, end, note)

    def _find_topics(self, state: RunState) -> tuple[State, str]:
        """How it ended, and what the person should know about it."""
        with ThreadPoolExecutor(PLACES_AT_ONCE) as pool:
            read = list(pool.map(lambda p: self._read_place(state, p), self.profile.places))
        items = [item for found in read for item in found or []]
        if all(found is None for found in read):
            return "failed", "None of your places could be read"
        why = "Only what fits your topics is shown, and nothing twice"
        with self._step(state, "Compare with your topics", "plain code", why) as step:
            matches = best_matches(items, self.profile, self._seen_topics(items))
            step.output = {
                "new": len(items), "kept": [[m.item.title, m.fits, m.item.place] for m in matches]
            }  # fmt: skip
        if not matches:
            return "done", "Nothing new fits your topics"
        why = "To find those to which you can add something of your own"
        with self._step(state, "Choose topics", "AI model", why) as step:
            topics = choose(matches, self.profile, self.model, [p.text for p in self.old_posts()])
            step.output = [t.model_dump(mode="json") for t in topics]
        self._stop_now()
        self.store.keep_topics(state["run_id"], topics)
        if any(t.question for t in topics):
            return "done", ""
        return "done", "The model gave no answer, so the best matches are shown without questions"

    def _read_place(self, state: RunState, place: Place) -> list[Item] | None:
        """None if it could not be read."""
        about, why = place.model_dump(), "You chose this place"
        with self._step(state, "Read a place", "search and reading", why, about) as step:
            try:
                names = find_names(place.where, self.profile.never_mention)
                if names and place.kind != "folder":  # a folder stays on this computer
                    raise SourceBlocked(str(PrivateName(names)))
                items = read_place(place, self._web, step.sent)
            except SourceBlocked as e:
                step.output = {"found": [], "problem": e.reason}
                return None
            except _Halted:
                raise
            except Exception:  # one strange place must not end the search
                step.output = {"found": [], "problem": "This place could not be read"}
                return None
            step.output = {"found": [i.title for i in items], "problem": ""}
        return items

    def _seen_topics(self, items: Iterable[Item]) -> set[str]:
        """A repo or a note can come back after a week, if it changed since it was shown."""
        week = time.time() - 7 * 24 * 3600
        shown: dict[str, float] = {}
        for t in self.store.topics():
            shown[t.topic["url"]] = max(t.shown, shown.get(t.topic["url"], 0))
        return {
            i.url
            for i in items
            if (at := shown.get(i.url))
            and (i.kind in ("news", "papers") or at > week or (i.at is not None and i.at <= at))
        }

    def old_posts(self) -> list[OldPost]:
        """What the person wrote before, and what they approved here."""
        here = [
            OldPost(text=text, day=time.strftime("%Y-%m-%d", time.localtime(at)))
            for _, text, at in self.store.approved()
        ]
        return [*self.profile.posts, *here]

    # Suggestions

    def suggestion(self, run_id: str) -> Suggestion | None:
        kept = self.store.suggestion(run_id)
        return Suggestion(**kept) if kept else None

    def suggest(self, run_id: str, request: Request) -> Suggestion:
        """Write new versions and check them. The post stays as it is, whatever happens."""
        run_id = self.store.run(run_id).id
        state = self._check_suggestion(run_id, request)
        post = Post(**state["post"])
        claims = claims_of(request.text, post.claims)
        said = [*state["answers"], *post.typed]
        notes, sources = self._noted(state)
        own = _own(state)
        suggestion = Suggestion(id=token_hex(6), request=request)
        self._keep_suggestion(run_id, suggestion)
        asked = request.model_dump(exclude={"text", "shown"}, exclude_defaults=True)
        try:
            with self._step(state, _SUGGEST, "AI model", "You asked for it", asked) as step:
                suggestion.changes = write(
                    request, claims, said, notes, sources, self.profile, self.model
                )
                step.output = [c.model_dump(mode="json") for c in suggestion.changes]
            suggestion.state = "checking"
            self._keep_suggestion(run_id, suggestion)
            words = _words(state, said)
            mine = [s for s in sources if s.id in own]
            for change in suggestion.changes:
                for i, version in enumerate(change.versions):
                    if version.state != "checking":
                        continue
                    why = "A new version must not say more than you or the source did"
                    with self._step(
                        state, "Check a suggestion", "AI model", why, version.text
                    ) as step:
                        change.versions[i] = checked = check_version(
                            request, claims[change.number - 1], change.number, version, words,
                            sources, mine, self.model,
                        )  # fmt: skip
                        step.output = checked.model_dump(mode="json")
                    self._keep_suggestion(run_id, suggestion)
            suggestion.state = "ready"
            self._keep_suggestion(run_id, suggestion)
        except _Halted as e:
            return suggestion.cut_off(str(e))  # whoever stopped it decides what is kept
        except ModelError as e:
            suggestion = suggestion.cut_off(str(e))
            suggestion.problem = str(e)
            with suppress(_Halted):
                self._keep_suggestion(run_id, suggestion)
        finally:
            self._halt = ""
        return suggestion

    def check_suggestion(self, run_id: str, request: Request) -> None:
        """An error says why this cannot be asked now."""
        self._check_suggestion(self.store.run(run_id).id, request)

    def _check_suggestion(self, run_id: str, request: Request) -> RunState:
        found = self._graph.get_state(_config(run_id))
        if not found.interrupts or found.interrupts[0].value["kind"] != "review":
            raise ReplyError(_NOT_WAITING)
        post = Post(**found.values["post"])
        check_shown(post, {"shown": request.shown})
        if problem := check_request(request, claims_of(request.text, post.claims)):
            raise ReplyError(problem)
        return found.values

    def _keep_suggestion(self, run_id: str, suggestion: Suggestion) -> None:
        with self._keeping:
            self._stop_now()
            self.store.keep_suggestion(run_id, suggestion)

    def drop(self, run_id: str, change: int | None = None) -> None:
        """The person keeps their own sentence, or all of them."""
        run_id = self.store.run(run_id).id
        suggestion = self.suggestion(run_id)
        if suggestion and change is not None and 0 <= change < len(suggestion.changes):
            self._finish(run_id, suggestion, [change])
        else:
            self.store.keep_suggestion(run_id, None)

    def _finish(self, run_id: str, suggestion: Suggestion, done: Sequence[int]) -> None:
        for change in done:
            suggestion.changes[change].done = True
        left = not all(c.done for c in suggestion.changes)
        self.store.keep_suggestion(run_id, suggestion if left else None)

    def look_at_version(self, run_id: str, number: int) -> dict[str, Any]:
        """An older text with its results."""
        post = Post(**self.store.version(self.store.run(run_id).id, number))
        return post.model_dump(mode="json", include={"text", "claims"})

    def published(self, run_id: str) -> None:
        """The person says that they posted the approved text."""
        run_id = self.store.run(run_id).id
        with self.store.hold(run_id):
            state = self.store.run(run_id).state
            if state not in ("approved", "published"):
                raise ReplyError("Approve the post first")
            self.store.set_state(run_id, "published")
            self.store.keep_suggestion(run_id, None)

    def delete(self, run_id: str) -> None:
        run_id = self.store.run(run_id).id
        with self.store.hold(run_id):
            self._saver.delete_thread(run_id)
            self.store.delete_run(run_id)

    def check_reply(self, run_id: str, reply: dict[str, Any]) -> None:
        """An error says why this reply cannot be used now."""
        run_id = self.store.run(run_id).id
        waiting = self.waiting(run_id)
        if not waiting:
            raise ReplyError(_NOT_WAITING)
        if waiting.kind == "answers" and "links" in reply:
            links = reply["links"]
            if not isinstance(links, list) or not all(isinstance(x, str) for x in links):
                raise ReplyError("Give the address of a page")
            state = self._graph.get_state(_config(run_id)).values
            _check_links(links, MAX_SOURCES - len(state.get("kept", [])))
            if not links:
                raise ReplyError("Give the address of a page")
            if {_page(u)["id"] for u in links} & {p["id"] for p in state.get("kept", [])}:
                raise ReplyError("The agent has read this page already")
        elif waiting.kind == "answers":
            answers = reply.get("answers")
            if not isinstance(answers, list) or not all(isinstance(a, str) for a in answers):
                raise ReplyError("The run is waiting for your answers")
            if any(len(a) > MAX_ANSWER for a in answers):
                raise ReplyError(f"An answer is too long. Use at most {MAX_ANSWER} characters")
        else:
            state = self._graph.get_state(_config(run_id)).values
            self._apply(state, Post(**state["post"]), reply)

    # The steps

    def _build(self) -> Any:
        graph = StateGraph(RunState)
        for name in (
            "open_pages", "take_notes", "decide", "search_web", "ask", "wait_for_answers",
            "write", "list_claims", "check_next", "review",
        ):  # fmt: skip
            graph.add_node(name, getattr(self, f"_{name}"))
        graph.add_edge(START, "open_pages")
        graph.add_edge("open_pages", "take_notes")
        graph.add_conditional_edges(
            "take_notes", _after_notes, ["take_notes", "decide", "wait_for_answers", END]
        )  # fmt: skip
        graph.add_conditional_edges(
            "decide", _after_decision, ["search_web", "open_pages", "decide", "ask"]
        )
        graph.add_edge("search_web", "decide")
        graph.add_edge("ask", "wait_for_answers")
        graph.add_conditional_edges(
            "wait_for_answers", _after_answers, ["write", "open_pages", END]
        )
        graph.add_edge("write", "list_claims")
        graph.add_edge("list_claims", "check_next")
        graph.add_conditional_edges(
            "check_next", lambda s: "check_next" if _unchecked(s) is not None else "review",
            ["check_next", "review"],
        )  # fmt: skip
        graph.add_edge("review", "list_claims")
        return graph.compile(checkpointer=self._saver)

    @contextmanager
    def _step(
        self, state: RunState, name: str, kind: Kind, why: str, input: Any = None
    ) -> Iterator[Step]:
        self._stop_now()
        if self._halt:
            raise _Halted("Paused")
        recorder = Recorder(self.store, state["run_id"], self._on_step)
        if hasattr(self.model, "on_call"):
            self.model.on_call = recorder.add_call
        if hasattr(self.model, "on_text"):
            self.model.on_text = self._watch
        try:
            with recorder.step(name, kind, why, input) as step:
                step.before_sending = self._stop_now
                yield step
        finally:
            self.live = ""

    def _to(self, state: RunState, new: State, note: str = "") -> None:
        self.store.set_state(state["run_id"], new, note)

    def _open_pages(self, state: RunState) -> RunState:
        self._to(state, "researching")
        pages = state.get("to_open", [])
        if not pages:
            return {"to_open": [], "to_read": []}
        with self._step(state, "Open pages", "search and reading", "To read them in full") as step:
            sources, problems = self._fetch(state, pages, step)
            step.output = {"read": [s.title for s in sources], "blocked": problems}
        found = {s.id: s.title for s in sources}
        idea = state["idea"] or next(iter(found.values()), "")[:MAX_TITLE]
        if not idea:
            self._to(state, "failed", f"The page could not be read. {'. '.join(problems)}")
            return {"to_read": [], "failed": True}
        if idea != state["idea"]:
            self.store.set_idea(state["run_id"], idea)
        return {
            "idea": idea,
            "in_a_row": 0,
            "to_open": [],
            "to_read": [{**p, "title": found[p["id"]]} for p in pages if p["id"] in found],
            "opened": [*state.get("opened", []), *(p["url"] for p in pages)],
            "blocked": [*state.get("blocked", []), *problems],
            "log": [*state.get("log", []), *(f"Could not read {p}" for p in problems)],
        }

    def _fetch(
        self, state: RunState, pages: Sequence[Page], step: Step
    ) -> tuple[list[Source], list[str]]:
        """Pages that were already read in this run are not opened again."""
        run_id = state["run_id"]
        saved = {s.id: s for s in self.store.sources(run_id, [p["id"] for p in pages])}
        problems, new = [], []
        for page in pages:
            if names := find_names(page["url"], self.profile.never_mention):
                problems.append(f"{_site(page['url'])}: {PrivateName(names)}")
            elif page["id"] not in saved:
                step.sent(_site(page["url"]), page["url"])
                new.append(page)
        read = read_all([(p["id"], p["title"], p["url"]) for p in new], self._web, self._stop_now)
        for page, source in zip(new, read, strict=True):
            if isinstance(source, SourceBlocked):
                problems.append(f"{_site(page['url'])}: {source.reason}")
            else:
                self.store.save_source(run_id, source)
                saved[source.id] = source
        return [saved[p["id"]] for p in pages if p["id"] in saved], problems

    def _take_notes(self, state: RunState) -> RunState:
        """One source at a time, so that a stop never loses more than one."""
        if not state["to_read"]:
            return {}
        page, *left = state["to_read"]
        [source] = self.store.sources(state["run_id"], [page["id"]])
        why = "To find the sentences that matter for the idea"
        with self._step(state, "Take notes", "AI model", why, page["title"]) as step:
            try:
                found = take_notes(state["idea"], source, self.model)
            except ModelUnavailable:
                raise
            except ModelError as e:
                found = SourceNotes(why=f"The model could not read it: {e}", notes=[])
            step.output = found.model_dump()
        # A link the person gave is kept anyway: claims can still be checked against it
        run = self.store.run(state["run_id"])
        keep = bool(found.notes) or page["url"] in [*run.links, *run.own_links]
        result = "Kept" if keep else "Dropped"
        return {
            "to_read": left,
            "kept": [*state.get("kept", []), *([{**page, "why": found.why}] if keep else [])],
            "notes": [*state.get("notes", []), *(n.model_dump() for n in found.notes)],
            "log": [*state.get("log", []), f'{result} "{page["title"]}": {found.why}'],
        }

    def _decide(self, state: RunState) -> RunState:
        run = self.store.run(state["run_id"])
        if not run.own_idea and any(p["own"] for p in state.get("kept", [])):
            return {"action": None}  # only about the person's own work, and the web knows nothing
        status = Status(
            idea=state["idea"],
            results=state.get("results", []),
            log=state.get("log", []),
            kept=[p["title"] for p in state.get("kept", [])],
            searched=state.get("searched", []),
            opened=state.get("opened", []),
            searches_left=0
            if state.get("search_off")
            else FOR_RESEARCH - len(state.get("searched", [])),
            pages_left=MAX_PAGES - len(state.get("opened", [])),
            sources_left=MAX_SOURCES - len(state.get("kept", [])),
        )
        turns, confused = state.get("turns", 0) + 1, state.get("confused", 0)
        if turns > MAX_TURNS or confused >= 2 or status.is_used_up():
            return {"action": None}
        with self._step(
            state, "Decide what to do", "AI model", "Only this step is the model's own choice"
        ) as step:
            try:
                action = decide(status, self.model)
            except ModelUnavailable:
                raise
            except ModelError as e:
                step.output = {"problem": str(e)}
                return {"turns": turns, "confused": confused + 1, "action": {"tool": "again"}}
            instead_of = ""
            unread = [i for i, r in enumerate(status.results, 1) if r.url not in status.opened]
            if action.tool == "search_web" and state.get("in_a_row", 0) >= 2 and unread:
                instead_of = action.query
                why = "Two searches in a row, so the first results are read before the next one"
                action = Action(why=why, tool="read_pages", results=unread[:3])
            problem = status.problem_with(action)
            step.output = {**action.model_dump(), "problem": problem, "instead_of": instead_of}
        if problem:
            log = [*state.get("log", []), f"That could not be done: {problem}"]
            again = {"tool": "again"}
            return {"turns": turns, "confused": confused + 1, "action": again, "log": log}
        chosen = status.chosen(action) if action.tool == "read_pages" else []
        room = min(status.pages_left, status.sources_left)
        return {
            "turns": turns,
            "confused": 0,
            "action": action.model_dump(),
            "to_open": [_page(r.url, r.title) for r in chosen[:room]],
        }

    def _search_web(self, state: RunState) -> RunState:
        query = state["action"]["query"]
        searched, results = [*state.get("searched", []), query], state.get("results", [])
        why = f"The model's own explanation: {state['action']['why']}"
        with self._step(state, "Search the web", "search and reading", why, query) as step:
            try:
                found = self._searcher.run(state["run_id"], query, FOR_RESEARCH, step.sent)
            except SearchOff as e:
                # Not kept as blocked: the service may be on when the claims are checked
                step.output = {"blocked": str(e)}
                return {"search_off": True}
            except (SearchBlocked, PrivateName) as e:
                step.output = {"blocked": str(e)}
                log = [*state.get("log", []), f'The search "{query}" did not work: {e}']
                blocked = [*state.get("blocked", []), str(e)]
                confused = state.get("confused", 0) + 1
                return {
                    "searched": searched, "log": log, "blocked": blocked, "confused": confused,
                    "in_a_row": state.get("in_a_row", 0) + 1,
                }  # fmt: skip
            step.output = found.model_dump()
        known = {r["url"] for r in results}
        new = [r.model_dump() for r in found.results if r.url not in known]
        log = [*state.get("log", []), f'Searched for "{query}": {len(new)} new results']
        in_a_row = state.get("in_a_row", 0) + 1
        return {
            "searched": searched, "results": [*results, *new], "log": log, "in_a_row": in_a_row,
        }  # fmt: skip

    def _ask(self, state: RunState) -> RunState:
        why = "Only you know what you saw and think"
        with self._step(state, "Write questions", "AI model", why) as step:
            notes, sources = self._noted(state)
            questions = write_questions(state["idea"], notes, sources, self.model, _own(state))
            # The question that made the person choose the topic comes first
            topic = self.store.topic_of(state["run_id"])
            first = [topic.topic["question"]] if topic and topic.topic["question"] else []
            step.output = list(dict.fromkeys([*first, *questions]))[:3]
        return {"questions": step.output}

    def _wait_for_answers(self, state: RunState) -> RunState:
        data = {"questions": state["questions"], "sources": _links(state.get("kept", []))}
        self._to(state, "waiting for answers")
        reply = interrupt({"kind": "answers", "data": data})
        if links := reply.get("links"):
            self.store.add_links(state["run_id"], links)
            return {"to_open": [_page(u) for u in dict.fromkeys(links)]}
        given = reply["answers"]
        with self._step(state, "Your answers", "waiting for you", "", state["questions"]) as step:
            step.output = given
        self.store.keep_answers(state["run_id"], [])  # they are in the run now
        answers = [a.strip() for a in given if a.strip()]
        if not answers and not state.get("notes"):
            self._to(
                state, "failed",
                "There is nothing to write from: no source was found and no question was answered",
            )  # fmt: skip
            return {"answers": [], "failed": True}
        self._to(state, "writing")
        return {"answers": answers}

    def _write(self, state: RunState) -> RunState:
        notes, sources = self._noted(state)
        why = "From your answers and the notes only"
        with self._step(state, "Write the draft", "AI model", why, state["answers"]) as step:
            draft, problems = write_draft(
                state["idea"],
                state["answers"],
                notes,
                sources,
                self.profile,
                self.model,
                _own(state),
            )
            step.output = {**draft.model_dump(), "problems": problems}
        opening = draft.openings[0]
        text = f"{opening}\n\n{draft.body}"
        post = Post(text=text, openings=draft.openings, opening=opening, version=1)
        self._keep(state, post, 0, "First draft")
        return {"problems": problems, "post": post.model_dump(mode="json")}

    def _list_claims(self, state: RunState) -> RunState:
        post = Post(**state["post"])
        if [c.key for c in post.claims] == with_context(split_draft(post.text)):
            return {}  # the text did not change
        why = "Every outside fact and every experience has to be checked"
        with self._step(state, "List the claims", "AI model", why, post.text) as step:
            said = [*state["answers"], *post.typed]
            claims = list_claims(post.text, said, self.model, post.claims)
            step.output = [{"text": c.text, "kind": c.kind} for c in claims]
        return {"post": post.model_copy(update={"claims": claims}).model_dump(mode="json")}

    def _check_next(self, state: RunState) -> RunState:
        index = _unchecked(state)
        if index is None:
            return {}
        post = Post(**state["post"])
        claim = post.claims[index]
        words = _words(state, [*state["answers"], *post.typed])
        own = [p["id"] for p in state.get("kept", []) if p["own"]]
        kept = state.get("kept", [])
        opened, closed, more = list(state.get("opened", [])), list[str](), list[Page]()
        why = "An experience must be yours" if claim.kind == "own" else "A fact needs a source"

        with self._step(state, "Check a claim", "AI model", why, claim.text) as step:

            def find_more(text: str) -> tuple[list[Source], list[str]]:
                try:
                    found = self._searcher.run(state["run_id"], text, MAX_SEARCHES, step.sent)
                except (SearchBlocked, PrivateName) as e:
                    return [], [str(e)]
                kept_ids = {p["id"] for p in kept}
                pages = [_page(r.url, r.title) for r in found.results]
                saved = {s.id for s in self._sources(state, pages)}
                # A page read for something else may answer this. A blocked one is not tried again
                pages = [
                    p for p in pages
                    if p["id"] not in kept_ids and (p["id"] in saved or p["url"] not in opened)
                ][:2]  # fmt: skip
                sources, problems = self._fetch(state, pages, step)
                closed.extend(problems)
                opened.extend(p["url"] for p in pages)
                more.extend(p for p in pages if p["id"] in {s.id for s in sources})
                return sources, problems

            claim = check(
                claim,
                words,
                self._sources(state, state.get("kept", [])),
                self.store.sources(state["run_id"], own),
                state.get("blocked", []),
                self.model,
                find_more,
            )
            step.output = claim.model_dump(mode="json")
        post.claims[index] = claim
        # A page found for one claim is kept if it says something about it
        quoted = {q.source_id for q in claim.quotes}
        return {
            "post": post.model_dump(mode="json"),
            "opened": list(dict.fromkeys(opened)),
            "blocked": list(dict.fromkeys([*state.get("blocked", []), *closed])),
            "kept": [*kept, *(p for p in more if p["id"] in quoted)],
        }

    def _review(self, state: RunState) -> RunState:
        post = Post(**state["post"])
        if not post.approved:
            self._to(state, "in review")
        if not post.version:
            post.version = 1
            self._keep(state, post, 0, "The text so far")
        self._keep(state, post)  # now it has its results
        reply = interrupt({"kind": "review"})
        with self._step(state, "Your decision", "waiting for you", "", reply):
            new = self._apply(state, post, reply)
        suggestion = self.suggestion(state["run_id"])
        if new.text != post.text and new.version == post.version:
            new = self._new_version(state, post, new, name_of(reply, suggestion))
        if reply["do"] == "accept" and suggestion:
            self._finish(state["run_id"], suggestion, [change for change, _ in reply["picks"]])
        if new.approved and not post.approved:
            self.store.approve(state["run_id"], final_text(new, self._cited(state, new)))
        elif post.approved and not new.approved:
            self.store.cancel_approval(state["run_id"])
        return {"post": new.model_dump(mode="json")}

    # Helpers

    def _keep(self, state: RunState, post: Post, parent: int = 0, what: str = "") -> None:
        kept = post.model_dump(mode="json")
        self.store.keep_version(state["run_id"], post.version, parent, what, kept)

    def _new_version(self, state: RunState, old: Post, new: Post, what: str) -> Post:
        last = self.store.versions(state["run_id"])[-1].number
        new = new.model_copy(update={"version": last + 1})
        self._keep(state, new, old.version, what)
        return new

    def _go_back(self, run_id: str, post: Post, reply: dict[str, Any]) -> Post:
        check_shown(post, reply)
        parent, child = _next_to(post, self.store.versions(run_id))
        match reply:
            case {"do": "undo"}:
                number, problem = parent, "There is nothing to undo"
            case {"do": "redo"}:
                number, problem = child, "There is nothing to redo"
            case _:
                number, problem = reply.get("version"), "There is no such version"
        try:
            if type(number) is not int:
                raise NoRun(number)
            return restored(post, Post(**self.store.version(run_id, number)))
        except NoRun as e:
            raise ReplyError(problem) from e

    def _apply(self, state: RunState, post: Post, reply: dict[str, Any]) -> Post:
        if reply.get("do") in ("undo", "redo", "restore"):
            return self._go_back(state["run_id"], post, reply)
        cited, suggestion = self._cited(state, post), self.suggestion(state["run_id"])
        if reply.get("do") in ("edit", "accept"):  # typing a version by hand makes it nobody's
            known = [*post.written, *self._suggested(state["run_id"])]
            post = post.model_copy(update={"written": list(dict.fromkeys(known))})
        return apply(post, reply, self.profile.never_mention, cited, suggestion)

    def _suggested(self, run_id: str) -> list[str]:
        """Every sentence the model ever offered, also those that were not taken."""
        return [
            sentence
            for changes in self.store.outputs(run_id, _SUGGEST)
            for change in changes or []
            for version in change["versions"]
            for sentence in split_draft(version["text"])
        ]

    def _cited(self, state: RunState, post: Post) -> list[dict[str, str]]:
        """The sources that support something in the text."""
        proof = {
            q.source_id for c in post.claims if c.result == Verdict.SUPPORTED for q in c.quotes
        }
        return _links([p for p in state.get("kept", []) if p["id"] in proof])

    def _shown(self, state: RunState, post: Post) -> dict[str, Any]:
        """Everything a screen needs."""
        cited, private = self._cited(state, post), self.profile.never_mention
        versions = self.store.versions(state["run_id"])
        parent, child = _next_to(post, versions)
        said = [*state.get("answers", []), *post.typed]
        problems = state.get("problems", [])
        if problems:  # some may be solved by now
            old = [p.text for p in self.profile.posts]
            still = text_problems(post.text, said, *self._noted(state), old)
            problems = [p for p in problems if p in still]
        return {
            **post.model_dump(mode="json", exclude={"written"}),
            "versions": [v.model_dump() for v in versions],
            "can_undo": parent > 0,
            "can_redo": child > 0,
            "final": final_text(post, cited),
            "comment": sources_text(cited) if post.cite == "comment" and cited else "",
            "problems": problems,
            "ways": [ways(c) for c in post.claims],
            "open": [i for i, c in enumerate(post.claims, 1) if c.open],
            "names": names_left(post, private, cited),
            "why_not": why_not(post, private, cited),
            "sources": cited,
            "titles": {p["id"]: p["title"] for p in state.get("kept", [])},
        }

    def _sources(self, state: RunState, pages: Sequence[Page]) -> list[Source]:
        return self.store.sources(state["run_id"], [p["id"] for p in pages])

    def _noted(self, state: RunState) -> tuple[list[Note], list[Source]]:
        notes = [Note(**n) for n in state.get("notes", [])]
        return notes, self._sources(state, state.get("kept", []))


def _next_to(post: Post, versions: Sequence[Version]) -> tuple[int, int]:
    """The version this one was made from, and the newest one made from this. 0 if there is none."""
    parent = next((v.parent for v in versions if v.number == post.version), 0)
    return parent, max((v.number for v in versions if v.parent == post.version > 0), default=0)


def _check_links(links: Sequence[str], room: int) -> None:
    if len(links) > room:
        raise ReplyError(f"At most {MAX_SOURCES} sources can be used for a post")
    for link in links:
        try:
            check_address(link)
        except SourceBlocked as e:
            raise ReplyError(f"{link}: {e.reason}") from e


def _own(state: RunState) -> set[str]:
    """The sources that the person made."""
    return {p["id"] for p in state.get("kept", []) if p["own"]}


def _words(state: RunState, said: Sequence[str]) -> Source:
    return words_of(state["idea"] if state.get("own_idea", True) else "", said)


def _after_notes(state: RunState) -> str:
    if state.get("failed"):
        return END
    if state["to_read"]:
        return "take_notes"
    # With questions there already, the person added a source
    return "wait_for_answers" if state.get("questions") else "decide"


def _after_answers(state: RunState) -> str:
    if state.get("to_open"):
        return "open_pages"
    return END if state.get("failed") else "write"


def _after_decision(state: RunState) -> str:
    tool = (state["action"] or {}).get("tool", "finish")
    return {"search_web": "search_web", "read_pages": "open_pages", "again": "decide"}.get(
        tool, "ask"
    )


def _unchecked(state: RunState) -> int | None:
    """The first claim without a result."""
    claims = [Claim(**c) for c in state["post"]["claims"]]
    return next((i for i, c in enumerate(claims) if c.open and c.result is None), None)


def _config(run_id: str) -> dict[str, Any]:
    # Every claim is a step of its own, so a post can take many
    return {"configurable": {"thread_id": run_id}, "recursion_limit": 1000}


def _page(url: str, title: str = "", own: bool = False) -> Page:
    # The same address always gets the same id, so a page is never read twice in a run
    id = f"s{hashlib.sha256(url.encode()).hexdigest()[:10]}"
    return Page(id=id, title=title, url=url, own=own)


def _site(url: str) -> str:
    return urlsplit(url).hostname or url


def _links(pages: Sequence[Page]) -> list[dict[str, str]]:
    """For readers. Two addresses of one study on the same site are shown as one."""
    once = {(_site(p["url"]), work_of(p["title"])): p for p in reversed(pages)}
    return [{"title": p["title"], "url": p["url"]} for p in pages if p in once.values()]
