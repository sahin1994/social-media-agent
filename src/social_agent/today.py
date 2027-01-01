"""Topics for today: when to look, what was found, and what the person does with it."""

import time
from typing import Any

from social_agent.graph import MAX_IDEA, Agent
from social_agent.profile import OldPost, Profile
from social_agent.repeats import find_repeats
from social_agent.review import ReplyError
from social_agent.store import Run, SavedTopic

DAY = 24 * 3600
SHOWN_DAYS = 14  # earlier topics and the counts go back so far
MAX_EARLIER = 10
KEPT_SEARCHES = 10  # their steps. The topics themselves are kept longer
ABOUT = 160  # characters of the changes in a repo that become the idea
JUST_MADE = 10  # seconds. A search is made first, and begins a moment later
_ONE_AT_A_TIME = "0"  # no run has this number
_MISSING = {
    "topics": "Say first which topics you write about",
    "places": "Say first which places to read",
}


def begin(agent: Agent, again: bool = False) -> tuple[str, bool]:
    """The search of today, and whether it was made now. Two windows never make two."""
    if missing := _missing(agent.profile):
        raise ReplyError(_MISSING[missing])
    store = agent.store
    with store.hold(_ONE_AT_A_TIME):
        runs = store.runs("topics")
        if runs:
            last = runs[0]
            waits = last.state == "researching" and not last.note
            is_going = store.is_held(last.id) or (waits and time.time() - last.created < JUST_MADE)
            if is_going or not (again or _is_old(last)):
                return last.id, False
        for old in runs[KEPT_SEARCHES - 1 :]:
            agent.delete(old.id)
        return store.new_run("Topics for today", kind="topics").id, True


def overview(agent: Agent) -> dict[str, Any]:
    """Everything the screen shows."""
    store = agent.store
    last = next(iter(store.runs("topics")), None)
    topics = store.topics(time.time() - SHOWN_DAYS * DAY)
    states = [t.state for t in topics]
    missing = _missing(agent.profile)
    earlier = [t for t in topics if t.state == "new" and (not last or t.run_id != last.id)]
    return {
        "needs": missing,
        "stale": not missing and (not last or _is_old(last)),
        "search": _search(agent, last) if last else None,
        "topics": [_shown(t) for t in topics if last and t.run_id == last.id],
        "earlier": [_shown(t) for t in earlier[:MAX_EARLIER]],
        "counts": {
            "shown": len(states),
            "written": states.count("written"),
            "turned_down": states.count("turned down"),
        },
    }


def start(agent: Agent, topic_id: int, idea: str = "") -> str:
    """Make a post from a topic. A second click gives the same post, and other words a new one."""
    store = agent.store
    with store.hold(_ONE_AT_A_TIME):
        saved = store.topic(topic_id)
        idea = idea.strip()
        if saved.post_id and idea in ("", store.run(saved.post_id).idea):
            return saved.post_id
        topic, url = saved.topic, saved.topic["url"]
        if topic["kind"] == "folder":
            # Only the person knows which words of a note are theirs, and can be used
            if not idea:
                raise ReplyError("Write the idea in your own words. A note is not used as it is")
            run_id = agent.new(idea)
        elif topic["kind"] == "repo":
            about = f"{topic['title']}: {_beginning(topic['text'])}"
            run_id = agent.new(idea or about, [], [url, f"{url}/commits"], own_idea=bool(idea))
        else:
            run_id = agent.new(idea or topic["title"], [url], own_idea=bool(idea))
        store.mark_topic(topic_id, "written", run_id)
        return run_id


def _beginning(changes: str) -> str:
    """The newest changes of a repo. All of them are on the page that is read."""
    about = ""
    for change in changes.split(". "):
        if about and len(about) + len(change) > ABOUT:
            break
        about += f". {change}" if about else change
    return about.rstrip(".")[:MAX_IDEA]


def turn_down(agent: Agent, topic_id: int, is_down: bool = True) -> None:
    saved = agent.store.topic(topic_id)
    if saved.state == "written":
        raise ReplyError("You already made a post from this topic")
    agent.store.mark_topic(topic_id, "turned down" if is_down else "new")


def repeats(agent: Agent, idea: str) -> list[dict[str, Any]]:
    """Old posts about the same thing. `post` is the run, if it was written here."""
    here = {OldPost(text=text).text: run_id for run_id, text, _ in agent.store.approved()}
    days = {p.text: p.day for p in agent.old_posts()}
    return [
        {"text": text, "day": days[text], "post": here.get(text)}
        for text in find_repeats(idea, list(days))
    ]


def _missing(profile: Profile) -> str:
    return "topics" if not profile.topics else "places" if not profile.places else ""


def _is_old(run: Run) -> bool:
    """From another day on the person's clock."""
    return time.localtime(run.created)[:3] != time.localtime()[:3]


def _search(agent: Agent, run: Run) -> dict[str, Any]:
    places = [
        {
            **step.input,
            "found": None if step.output is None else len(step.output["found"]),
            "problem": step.error or (step.output or {}).get("problem", ""),
        }
        for step in agent.store.steps(run.id)
        if step.name == "Read a place"
    ]
    doing = agent.doing(run.id)
    return {
        "id": run.id, "created": run.created, "doing": doing, "note": run.note, "places": places,
    }  # fmt: skip


def _shown(saved: SavedTopic) -> dict[str, Any]:
    return {
        **saved.topic, "id": saved.id, "state": saved.state, "shown": saved.shown,
        "post": saved.post_id,
    }  # fmt: skip
