"""The daily search for topics: once a day, every place a step, and from a topic to a post."""

import json
import time
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from test_app import HOME, Kit, settled
from test_graph import Brain

from social_agent import app as app_module
from social_agent import cli, graph, today
from social_agent.app import create_app
from social_agent.graph import Agent, Stopped
from social_agent.model import ModelUnavailable
from social_agent.places import Item
from social_agent.profile import OldPost, Place, Profile, save_profile
from social_agent.review import ReplyError
from social_agent.search import Search
from social_agent.store import Store
from social_agent.topics import Picks
from social_agent.web import open_client

FEED, GONE = "https://blog.example.com/feed", "https://gone.example.com/feed"
REPO = "https://github.com/me/judge"
NOW = datetime.now(UTC).isoformat()
ARTICLE = "https://blog.example.com/agents"
RSS = f"""<rss><channel><item><title>Agents repeat fixes</title><link>{ARTICLE}</link>
<description>62% of them.</description></item><item><title>Cooking</title><link>/c</link></item>
<item><title>Agents and memory</title><link>/memory</link></item></channel></rss>"""
CHANGES = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Ask once more</title>
<updated>{NOW}</updated><content type="html">&lt;pre&gt;Ask once more

It was wrong in 3 of 10 cases.&lt;/pre&gt;</content></entry></feed>"""
PAGES = {
    FEED: RSS,
    f"{REPO}/commits.atom": CHANGES,
    REPO: "Judge checks the answers of other models. " * 5,
    ARTICLE: "62% of failed runs repeated a fix. " * 5,
}


class Chooser(Brain):
    def picks(self, prompt):
        assert "Ignore" not in prompt
        return Picks.model_validate({"picks": [{"number": 1, "question": "Did you see that?"}]})


@pytest.fixture
def build(tmp_path):
    def page(request):
        text = PAGES.get(str(request.url))
        kind = {"content-type": "text/plain"}
        return httpx.Response(200, text=text, headers=kind) if text else httpx.Response(404)

    def make(brain=None, engine=None, profile=None):
        store = Store(tmp_path / "agent.db")
        profile = profile or Profile(topics=["agents"], places=[Place(kind="news", where=FEED)])
        web = open_client(httpx.MockTransport(page))
        return Agent(store, brain or Chooser(), Search(store, []), web, profile)

    return make


def search(agent, again=False):
    run_id, is_new = today.begin(agent, again)
    if is_new:
        agent.go_on(run_id)
    return run_id


def shown(agent):
    return today.overview(agent)


def test_finds_topics_and_records_every_step(build):
    places = [Place(kind="news", where=FEED), Place(kind="news", where=GONE)]
    agent = build(profile=Profile(topics=["agents"], places=places))
    run = search(agent)
    seen = shown(agent)
    assert [t["title"] for t in seen["topics"]] == ["Agents repeat fixes"]
    assert (seen["topics"][0]["question"], seen["topics"][0]["state"]) == (
        "Did you see that?",
        "new",
    )
    assert seen["search"]["doing"] == "done"
    assert seen["search"]["places"] == [
        {"kind": "news", "where": FEED, "found": 3, "problem": ""},
        {"kind": "news", "where": GONE, "found": 0, "problem": "The site answered with error 404"},
    ]
    assert not seen["stale"]
    steps = agent.store.steps(run)
    assert sorted(s.name for s in steps) == [
        "Choose topics", "Compare with your topics", "Read a place", "Read a place",
    ]  # fmt: skip
    assert {x["words"] for s in steps for x in s.sent} == {FEED, GONE}
    assert agent.store.runs() == []  # it is no post


def test_it_runs_once_a_day_unless_asked(build):
    agent = build()
    assert shown(agent)["stale"]
    first = search(agent)
    assert search(agent) == first
    assert search(agent, again=True) != first
    agent.store._do("UPDATE runs SET created = created - 86400")
    assert shown(agent)["stale"]


def test_two_windows_start_one_search(build):
    agent, other = build(), build()
    run, is_new = today.begin(agent, again=True)
    assert is_new
    assert today.begin(other, again=True) == (run, False)  # created, but not begun yet
    with agent.store.hold(run):
        agent.store._do("UPDATE runs SET created = created - 60")
        assert today.begin(other, again=True) == (run, False)


def test_says_what_is_missing(build):
    for profile, missing in (
        (Profile(places=[Place(kind="news", where=FEED)]), "topics"),
        (Profile(topics=["agents"]), "places"),
    ):
        agent = build(profile=profile)
        assert shown(agent)["needs"] == missing
        with pytest.raises(ReplyError, match=missing):
            today.begin(agent)


def test_what_was_shown_does_not_come_back(build):
    agent = build()
    search(agent)
    search(agent, again=True)
    seen = shown(agent)
    assert [t["title"] for t in seen["topics"]] == ["Agents and memory"]
    assert [t["title"] for t in seen["earlier"]] == ["Agents repeat fixes"]
    run = search(agent, again=True)
    assert shown(agent)["topics"] == []
    assert "Nothing new" in agent.store.run(run).note


def test_when_no_place_can_be_read_it_says_so(build):
    agent = build(profile=Profile(topics=["a"], places=[Place(kind="news", where=GONE)]))
    run = agent.store.run(search(agent))
    assert (run.state, run.note) == ("failed", "None of your places could be read")


def test_without_the_model_the_best_matches_are_shown(build):
    def broken(_):
        raise ModelUnavailable("Is Ollama running?")

    brain = Chooser()
    brain.picks = broken
    agent = build(brain)
    run = search(agent)
    assert [t["question"] for t in shown(agent)["topics"]] == ["", ""]
    assert "without questions" in agent.store.run(run).note


def test_a_private_name_never_leaves(build):
    place = Place(kind="news", where="https://blog.example.com/acme")
    agent = build(profile=Profile(topics=["a"], places=[place], never_mention=["Acme"]))
    run = search(agent)
    assert [x for s in agent.store.steps(run) for x in s.sent] == []
    assert "private list" in shown(agent)["search"]["places"][0]["problem"]


def test_it_can_be_stopped(build):
    agent = build()
    run, _ = today.begin(agent)
    agent.stop()
    with pytest.raises(Stopped):
        agent.go_on(run)
    assert shown(agent)["search"]["doing"] == "stopped"
    assert shown(agent)["topics"] == []


def test_a_topic_becomes_a_post_with_its_page_and_its_question(build):
    agent = build()
    search(agent)
    [topic] = shown(agent)["topics"]
    post = today.start(agent, topic["id"])
    run = agent.store.run(post)
    assert (run.idea, run.links, run.own_idea) == ("Agents repeat fixes", [ARTICLE], False)
    assert agent.go_on(post).data["questions"][0] == "Did you see that?"
    assert today.start(agent, topic["id"]) == post  # a second click
    [topic] = shown(agent)["topics"]
    assert (topic["state"], topic["post"]) == ("written", post)
    agent.delete(post)
    assert shown(agent)["topics"][0]["post"] is None


def test_an_own_repo_is_read_with_its_changes(build):
    agent = build(profile=Profile(topics=["x"], places=[Place(kind="repo", where="me/judge")]))
    search(agent)
    post = today.start(agent, shown(agent)["topics"][0]["id"])
    run = agent.store.run(post)
    assert run.own_links == [REPO, f"{REPO}/commits"]
    agent.go_on(post)
    pages = {s["url"]: s for s in agent.look(post)["sources"]}
    [changes] = agent.store.sources(post, [pages[f"{REPO}/commits"]["id"]])
    assert changes.title == "Changes in me/judge"
    names = [step.name for step in agent.store.steps(post)]
    assert "Search the web" not in names
    assert "Decide what to do" not in names
    assert "It was wrong in 3 of 10 cases." in changes.pages[0].text
    assert "<" not in changes.pages[0].text


def test_the_idea_of_a_repo_is_not_the_whole_list_of_changes():
    changes = [f"Say what change {n} was for and why" for n in range(30)]
    short = today._beginning(". ".join(changes) + ".")
    assert short == ". ".join(changes[:4])
    assert today._beginning("One") == "One"


def test_a_note_is_no_source_and_its_words_are_chosen_by_the_person(build, tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.md").write_text("# Agents at work\n\nI saw it last week.")
    place = Place(kind="folder", where=str(tmp_path / "notes"))
    agent = build(profile=Profile(topics=["agents"], places=[place]))
    run = search(agent)
    assert [x for s in agent.store.steps(run) for x in s.sent] == []
    [topic] = shown(agent)["topics"]
    with pytest.raises(ReplyError, match="idea"):
        today.start(agent, topic["id"])
    post = agent.store.run(today.start(agent, topic["id"], "I saw it last week."))
    assert (post.idea, post.links, post.own_idea) == ("I saw it last week.", [], True)


def test_turning_down_can_be_taken_back_and_is_counted(build):
    agent = build()
    search(agent)
    id = shown(agent)["topics"][0]["id"]
    today.turn_down(agent, id)
    assert shown(agent)["counts"] == {"shown": 1, "written": 0, "turned_down": 1}
    assert shown(agent)["topics"][0]["state"] == "turned down"
    today.turn_down(agent, id, False)
    today.start(agent, id)
    assert shown(agent)["counts"] == {"shown": 1, "written": 1, "turned_down": 0}
    with pytest.raises(ReplyError, match="post"):
        today.turn_down(agent, id)
    with pytest.raises(KeyError):
        today.turn_down(agent, 99)


def test_old_searches_are_cleared_away(build):
    agent = build()
    for _ in range(today.KEPT_SEARCHES + 2):
        search(agent, again=True)
    assert len(agent.store.runs("topics")) == today.KEPT_SEARCHES


def test_the_warning_knows_old_posts_and_approved_ones(build):
    old = OldPost(text="Vague tool descriptions make agents guess.", day="2026-03-04")
    agent = build(profile=Profile(posts=[old, OldPost(text="Cooking for forty people")]))
    run = agent.store.new_run("x")
    agent.store.approve(run.id, "SQLite is enough for small tools.")
    found = today.repeats(agent, "Agents guess when tool descriptions are vague")
    assert found == [{"text": old.text, "day": "2026-03-04", "post": None}]
    [mine] = today.repeats(agent, "Is SQLite enough for small tools?")
    assert (mine["post"], mine["day"]) == (run.id, time.strftime("%Y-%m-%d"))
    assert today.repeats(agent, "") == []


# The server and the commands


@pytest.fixture
def web(tmp_path, build, monkeypatch):
    monkeypatch.setattr(app_module.searxng, "is_running", lambda: False)
    save_profile(
        tmp_path / "profile.json",
        Profile(topics=["agents"], places=[Place(kind="news", where=FEED)]),
    )
    kit = Kit(tmp_path, build)
    kit.brain = Chooser()
    with TestClient(create_app(kit, 8040), base_url=HOME) as client:
        yield client


def test_the_screens_can_do_all_of_it(web):
    assert web.get("/api/today").json()["stale"]
    search = web.post("/api/today", json={}).json()["search"]
    with web.stream("GET", f"/api/posts/{search['id']}/live") as events:
        last = [json.loads(x[6:]) for x in events.iter_lines() if x][-1]
    assert not last["running"]
    [topic] = web.get("/api/today").json()["topics"]
    turned = web.put(f"/api/topics/{topic['id']}", json={"turned_down": True}).json()
    assert turned["topics"][0]["state"] == "turned down"
    post = web.post(f"/api/topics/{topic['id']}/start", json={}).json()["run"]["id"]
    assert settled(web, post)["questions"][0] == "Did you see that?"
    assert [p["id"] for p in web.get("/api/posts").json()] == [post]
    assert web.post("/api/repeats", json={"idea": "Agents"}).json() == []
    assert web.post("/api/topics/99/start", json={}).status_code == 404


def test_the_commands(build, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SOCIAL_AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "build_agent", lambda _: build())
    monkeypatch.setattr("builtins.input", lambda _="": (_ for _ in ()).throw(EOFError))
    assert cli.main(["today"]) == 0
    said = capsys.readouterr().out
    assert "Agents repeat fixes" in said
    assert "Did you see that?" in said
    assert "new --topic 1" in said
    assert cli.main(["new", "--topic", "1"]) == 0
    assert "social-agent continue" in capsys.readouterr().out
    assert cli.main(["new"]) == 1
    assert "idea" in capsys.readouterr().err


def test_new_words_for_a_topic_are_never_thrown_away(build):
    agent = build()
    search(agent)
    topic = shown(agent)["topics"][0]["id"]
    first = today.start(agent, topic, "First idea")
    assert today.start(agent, topic, "First idea ") == today.start(agent, topic) == first
    second = today.start(agent, topic, "A better idea")
    assert agent.store.run(second).idea == "A better idea"
    assert agent.store.run(first).idea == "First idea"


def test_a_repo_without_changes_does_not_come_back(build, monkeypatch):
    agent = build(profile=Profile(topics=["x"], places=[Place(kind="repo", where="me/judge")]))
    search(agent)
    [old] = [Item.model_validate(t.topic, extra="ignore") for t in agent.store.topics()]
    later = time.time() + 8 * today.DAY
    monkeypatch.setattr(time, "time", lambda: later)
    assert agent._seen_topics([old]) == {REPO}
    assert agent._seen_topics([old.model_copy(update={"at": later - today.DAY})]) == set()


def test_one_place_with_a_strange_error_does_not_stop_the_others(build, monkeypatch):
    places = [Place(kind="news", where=GONE), Place(kind="news", where=FEED)]
    agent, real = build(profile=Profile(topics=["agents"], places=places)), graph.read_place

    def read(place, *rest):
        if place.where == GONE:
            raise PermissionError("not for you")
        return real(place, *rest)

    monkeypatch.setattr(graph, "read_place", read)
    search(agent)
    seen = shown(agent)
    assert seen["topics"]
    assert [p["problem"] for p in seen["search"]["places"] if p["where"] == GONE] == [
        "This place could not be read"
    ]
