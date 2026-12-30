import json

import httpx
import pytest

from social_agent import searxng
from social_agent.profile import PrivateName
from social_agent.search import (
    Result,
    Search,
    SearchBlocked,
    SearchOff,
    SearxngEngine,
    TavilyEngine,
)
from social_agent.store import Store

ONE = [Result(title="A", url="https://a.com", snippet="about a")]


class Engine:
    def __init__(self, name, *replies):
        self.name, self.site, self.replies, self.asked = (
            name,
            f"{name.lower()}.com",
            list(replies),
            [],
        )

    is_on = True

    def is_ready(self):
        return self.is_on

    def search(self, query):
        self.asked.append(query)
        reply = self.replies.pop(0) if self.replies else ONE
        if isinstance(reply, Exception):
            raise reply
        return reply


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 1))
        self.now += seconds

    def __init__(self):
        self.slept = []


@pytest.fixture
def setup(tmp_path):
    store, clock = Store(tmp_path / "agent.db"), Clock()

    def build(*engines, names=()):
        return Search(store, engines, names, clock, clock.sleep), clock

    build.run = store.new_run("x").id
    build.other = store.new_run("y").id
    return build


def test_a_private_name_stops_the_search_before_anything_is_sent(setup):
    google = Engine("Google")
    search, _ = setup(google, names=["Acme Corp"])
    with pytest.raises(PrivateName):
        search.run(setup.run, "agents at acme-corp", 6)
    assert google.asked == []


def test_reports_what_was_sent_and_where(setup):
    sent = []
    search, _ = setup(Engine("Google", SearchBlocked("Google refused")), Engine("Yahoo"))
    found = search.run(setup.run, "agents", 6, lambda *x: sent.append(x))
    assert (found.engine, found.results) == ("Yahoo", ONE)
    assert found.note == "Google refused, so Yahoo was used"
    assert sent == [("google.com", "agents"), ("yahoo.com", "agents")]


def test_the_same_search_is_sent_once_a_day(setup):
    google = Engine("Google")
    search, clock = setup(google)
    first = search.run(setup.run, "agents", 6)
    again = search.run(setup.other, "  Agents ", 6)
    assert again.results == first.results
    assert "saved" in again.note
    assert len(google.asked) == 1
    clock.now += 25 * 3600
    search.run(setup.run, "agents", 6)
    assert len(google.asked) == 2


def test_all_refusing_gives_every_reason(setup):
    search, _ = setup(
        Engine("Google", SearchBlocked("Google refused")),
        Engine("Yahoo", SearchBlocked("Yahoo was too slow")),
    )
    with pytest.raises(SearchBlocked, match="Google refused; Yahoo was too slow"):
        search.run(setup.run, "agents", 6)


def test_a_refused_search_is_not_saved_as_an_answer(setup):
    google = Engine("Google", SearchBlocked("Google refused"))
    search, _ = setup(google)
    with pytest.raises(SearchBlocked):
        search.run(setup.run, "agents", 6)
    assert search.run(setup.run, "agents", 6).results == ONE


def test_nothing_found_is_not_the_same_as_blocked(setup):
    search, _ = setup(Engine("Google", []), Engine("Yahoo", []))
    assert search.run(setup.run, "agents", 6).results == []


def test_the_next_engine_is_asked_when_one_finds_nothing(setup):
    search, _ = setup(Engine("Google", []), Engine("Yahoo"))
    assert search.run(setup.run, "agents", 6).results == ONE


def test_a_search_service_that_is_off_sends_nothing_and_uses_no_search(setup):
    google = Engine("Google")
    google.is_on = False
    search, _ = setup(google)
    sent = []
    with pytest.raises(SearchOff, match="not running"):
        search.run(setup.run, "agents", 1, lambda *words: sent.append(words))
    assert (sent, google.asked) == ([], [])
    google.is_on = True
    assert search.run(setup.run, "agents", 1).results == ONE


def test_an_engine_that_is_off_is_passed_over(setup):
    google, tavily = Engine("Google"), Engine("Tavily")
    google.is_on = False
    search, _ = setup(google, tavily)
    assert search.run(setup.run, "agents", 1).engine == "Tavily"
    assert google.asked == []


def test_a_post_has_a_limit(setup):
    google = Engine("Google")
    search, _ = setup(google)
    for i in range(6):
        search.run(setup.run, f"agents {i}", 6)
    with pytest.raises(SearchBlocked, match="6 searches"):
        search.run(setup.run, "one more", 6)
    search.run(setup.run, "one more", 10)
    assert len(google.asked) == 7


def test_an_hour_has_a_limit_for_all_posts_together(setup):
    google = Engine("Google")
    search, clock = setup(google)
    for i in range(30):
        search.run(setup.run, f"agents {i}", 99)
    with pytest.raises(SearchBlocked, match="30 searches"):
        search.run(setup.other, "one more", 99)
    clock.now += 3600
    search.run(setup.other, "one more", 99)
    assert len(google.asked) == 31


def test_searches_are_five_seconds_apart(setup):
    search, clock = setup(Engine("Google"))
    search.run(setup.run, "a", 6)
    clock.now += 2
    search.run(setup.run, "b", 6)
    clock.now += 60
    search.run(setup.run, "c", 6)
    assert clock.slept == [3.0]


def web(status=200, body=None, error=None):
    asked = []

    def reply(request):
        asked.append(request)
        if error:
            raise error
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    return httpx.Client(transport=httpx.MockTransport(reply)), asked


def test_searxng_answers():
    body = {
        "results": [
            {"title": "A", "url": "https://a.com", "content": "about a"},
            {"title": "A again", "url": "https://a.com", "content": "about a"},
            {"title": "No web page", "url": "magnet:?x", "content": ""},
            {"title": None, "url": "https://b.com"},
        ],
        "unresponsive_engines": [],
    }
    client, asked = web(body=body)
    results = SearxngEngine("Google", "google cse", client).search("agents & tools")
    assert [r.url for r in results] == ["https://a.com", "https://b.com"]
    assert dict(asked[0].url.params) == {
        "q": "agents & tools", "engines": "google cse", "format": "json",
    }  # fmt: skip
    assert asked[0].url.host == "127.0.0.1"


@pytest.mark.parametrize(
    ("client", "reason"),
    [
        (web(body={"results": [], "unresponsive_engines": [["google cse", "CAPTCHA"]]}), "CAPTCHA"),
        (web(error=httpx.ConnectError("no")), "not running"),
        (web(error=httpx.ReadTimeout("slow")), "too slow"),
        (web(status=429), "429"),
        (web(body=["odd"]), "could not be read"),
    ],
)
def test_searxng_failing_is_a_blocked_search(client, reason):
    with pytest.raises(SearchBlocked, match=reason):
        SearxngEngine("Google", "google cse", client[0]).search("agents")


def test_tavily_keeps_its_key_out_of_the_address():
    client, asked = web(body={"results": [{"title": "A", "url": "https://a.com", "content": "a"}]})
    assert TavilyEngine("secret", client).search("agents")[0].snippet == "a"
    assert "secret" not in str(asked[0].url)
    assert asked[0].headers["authorization"] == "Bearer secret"
    assert json.loads(asked[0].content)["query"] == "agents"


def test_tavily_refusing_is_a_blocked_search():
    with pytest.raises(SearchBlocked, match="Tavily refused"):
        TavilyEngine("secret", web(status=401)[0]).search("agents")


def test_nothing_from_one_engine_and_a_refusal_from_the_other_is_blocked(setup):
    search, _ = setup(Engine("Google", []), Engine("Yahoo", SearchBlocked("Yahoo refused")))
    with pytest.raises(SearchBlocked, match="Yahoo refused"):
        search.run(setup.run, "agents", 6)


def test_the_search_service_is_reachable_only_from_this_computer(tmp_path, monkeypatch):
    commands, running = [], iter([False, True])
    monkeypatch.setattr(searxng, "is_running", lambda: next(running))
    monkeypatch.setattr(searxng, "_docker", lambda *words: commands.append(words))
    searxng.start(tmp_path)
    assert "127.0.0.1:8890:8080" in commands[-1]
    assert "{secret}" not in (tmp_path / "searxng" / "settings.yml").read_text()


def test_a_name_that_becomes_private_while_a_search_waits_is_not_sent(tmp_path):
    engine = Engine("Google")

    def sleep(_):
        search.private_names = ["Acme"]

    search = Search(Store(tmp_path / "a.db"), [engine], clock=lambda: 100.0, sleep=sleep)
    search.run("1", "first words", 10)
    with pytest.raises(PrivateName):
        search.run("1", "acme repeats fixes", 10)
    assert len(engine.asked) == 1
