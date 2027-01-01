"""The server: what the screens can ask for, and what is refused."""

import json

import pytest
from fastapi.testclient import TestClient
from test_graph import ANSWERS, FACT, STUDY, Brain, build  # noqa: F401

from social_agent import app as app_module
from social_agent.app import create_app
from social_agent.search import Search
from social_agent.store import Store

HOME = "http://127.0.0.1:8040"


class Kit:
    """Everything the server needs, with a stand-in for the model."""

    model_name, is_tested = "brain", True

    def __init__(self, folder, build):  # noqa: F811
        self.folder, self.brain, self._build = folder, Brain(), build
        self.store = Store(folder / "agent.db")
        self.search = Search(self.store, [])
        self.problem = ""

    def agent(self, on_step=None):
        from social_agent.profile import load_profile

        return self._build(self.brain, profile=load_profile(self.folder / "profile.json"))

    def model_problem(self):
        return self.problem


@pytest.fixture
def kit(tmp_path, build, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_module.searxng, "is_running", lambda: False)
    return Kit(tmp_path, build)


@pytest.fixture
def web(kit):
    with TestClient(create_app(kit, 8040), base_url=HOME) as client:
        yield client


def start(web, **more):
    reply = web.post("/api/posts", json={"idea": "Agents repeat fixes", "links": [STUDY], **more})
    assert reply.status_code == 200, reply.text
    id = reply.json()["run"]["id"]
    return id, settled(web, id)


def settled(web, id):
    """The post when the agent has finished what it can do now."""
    with web.stream("GET", f"/api/posts/{id}/live") as events:
        assert events.headers["content-type"].startswith("text/event-stream")
        last = [json.loads(x.removeprefix("data: ")) for x in events.iter_lines() if x][-1]
    assert last["running"] is False
    return web.get(f"/api/posts/{id}").json()


def reply_to(web, id, **reply):
    done = web.post(f"/api/posts/{id}/reply", json=reply)
    assert done.status_code == 200, done.text
    return settled(web, id)


def test_from_an_idea_to_a_published_post(web):
    id, post = start(web)
    assert (post["wants"], post["questions"][0]) == ("answers", "Did you see it?")
    post = reply_to(web, id, **ANSWERS)
    assert post["post"]["claims"][2]["text"] == FACT
    post = reply_to(web, id, do="approve", shown=post["post"]["text"])
    assert post["post"]["approved"]
    assert web.post(f"/api/posts/{id}/published").json()["run"]["state"] == "published"
    [listed] = web.get("/api/posts").json()
    assert (listed["id"], listed["state"], listed["doing"]) == (id, "published", "waiting")


def test_a_reply_that_cannot_be_used_is_answered_at_once(web, kit):
    id, _ = start(web)
    steps = len(kit.store.steps(id))
    done = web.post(f"/api/posts/{id}/reply", json={"do": "approve"})
    assert done.status_code == 422
    assert done.json() == {"problem": "The run is waiting for your answers"}
    assert len(kit.store.steps(id)) == steps


def test_a_start_that_cannot_work_is_explained(web):
    done = web.post("/api/posts", json={"idea": "A", "links": ["ftp://x"]})
    assert done.status_code == 422
    assert "ftp://x" in done.json()["problem"]
    assert web.post("/api/posts", json={"links": []}).json()["problem"]
    assert web.get("/api/posts").json() == []


def test_typed_answers_are_kept(web):
    id, _ = start(web)
    assert web.put(f"/api/posts/{id}/answers", json={"answers": ["Half", ""]}).status_code == 200
    assert web.get(f"/api/posts/{id}").json()["kept_answers"] == ["Half", ""]


def test_a_stopped_run_can_be_continued(web, kit):
    from social_agent.model import ModelUnavailable

    def broken(_):
        raise ModelUnavailable("Is Ollama running?")

    works, kit.brain.questions = kit.brain.questions, broken
    id, post = start(web)
    assert (post["doing"], post["run"]["note"]) == ("stopped", "Is Ollama running?")
    kit.brain.questions = works
    assert web.post(f"/api/posts/{id}/continue").status_code == 200
    assert settled(web, id)["wants"] == "answers"


def test_steps_are_short_in_the_list_and_full_one_by_one(web):
    id, _ = start(web)
    steps = web.get(f"/api/posts/{id}/steps").json()
    assert [s["name"] for s in steps][:2] == ["Open pages", "Take notes"]
    assert steps[0]["sent"] == [{"site": "example.com", "words": STUDY}]
    assert "output" not in steps[0]
    full = web.get(f"/api/posts/{id}/steps/1").json()
    assert full["output"]["blocked"] == []
    assert web.get(f"/api/posts/{id}/steps/99").status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/posts/9"), ("DELETE", "/api/posts/9"), ("GET", "/api/posts/9/steps"),
        ("GET", "/api/posts/9/live"), ("POST", "/api/posts/9/continue"),
        ("GET", "/api/posts/..%2f1"), ("GET", "/api/nothing"),
    ],
)  # fmt: skip
def test_what_does_not_exist_is_said_plainly(web, method, path):
    done = web.request(method, path)
    assert done.status_code == 404
    assert done.json()["problem"]


def test_a_busy_post_is_not_touched(web, kit):
    id, _ = start(web)
    with kit.store.hold(id):
        assert web.get(f"/api/posts/{id}").json()["doing"] == "running"
        for path in ("continue", "published"):
            assert web.post(f"/api/posts/{id}/{path}").status_code == 409
        assert web.delete(f"/api/posts/{id}").status_code == 409
        assert web.post(f"/api/posts/{id}/stop").status_code == 409


def test_delete(web):
    id, _ = start(web)
    assert web.delete(f"/api/posts/{id}").status_code == 200
    assert web.get("/api/posts").json() == []


def test_private_names_are_kept_and_used_at_once(web, kit):
    (kit.folder / "profile.json").write_text('{"rules": ["Short"], "never_mention": ["Old"]}')
    assert web.get("/api/profile").json()["never_mention"] == ["Old"]
    done = web.put("/api/profile", json={"never_mention": [" Example ", "", "Example"]})
    assert done.json()["never_mention"] == ["Example"]
    saved = json.loads((kit.folder / "profile.json").read_text())
    assert (saved["rules"], saved["never_mention"]) == (["Short"], ["Example"])
    assert (kit.folder / "profile.json").stat().st_mode & 0o777 == 0o600
    _, post = start(web)  # the study is on example.com
    assert "private list" in post["blocked"][0]


def test_a_broken_profile_is_reported_and_never_overwritten(web, kit):
    (kit.folder / "profile.json").write_text('{"never_mentoin": ["Acme"]}')
    assert web.put("/api/profile", json={"never_mention": ["B"]}).status_code == 500
    assert "Acme" in (kit.folder / "profile.json").read_text()
    assert "profile.json" in web.post("/api/posts", json={"idea": "A"}).json()["problem"]


def test_old_posts_and_topics_are_saved_one_part_at_a_time(web):
    old = {"text": "I broke it twice.", "day": "2026-05-31", "voice": True}
    web.put("/api/profile", json={"posts": [old]})
    web.put("/api/profile", json={"topics": ["AI agents"]})
    profile = web.get("/api/profile").json()
    assert (profile["posts"], profile["topics"]) == ([old], ["AI agents"])
    refused = web.put("/api/profile", json={"posts": [{**old, "text": str(i)} for i in range(4)]})
    assert (refused.status_code, "at most 3" in refused.json()["problem"]) == (422, True)
    assert web.get("/api/profile").json() == profile


def test_status_says_what_is_missing(web, kit, monkeypatch):
    kit.problem = "The model is not installed"
    seen = web.get("/api/status").json()
    assert seen["model"] == {
        "name": "brain", "problem": "The model is not installed", "tested": True,
    }  # fmt: skip
    assert seen["search"]["on"] is False
    assert seen["max_chars"] == 1300


def test_the_search_service_is_started_in_the_background(web, monkeypatch):
    started = []
    monkeypatch.setattr(app_module.searxng, "start", started.append)
    assert web.post("/api/search", json={"on": True}).status_code == 200
    assert web.get("/api/status").json()["search"]["problem"] == ""
    assert len(started) == 1


def test_a_search_service_that_does_not_start_is_explained(web, monkeypatch):
    def fail(_):
        raise app_module.searxng.SearxngError("Docker is not installed")

    monkeypatch.setattr(app_module.searxng, "start", fail)
    web.post("/api/search", json={"on": True})
    assert web.get("/api/status").json()["search"]["problem"] == "Docker is not installed"


# Who may ask


def test_only_this_computer_by_its_own_name(kit):
    with TestClient(create_app(kit, 8040), base_url="http://evil.example:8040") as other:
        assert other.get("/api/posts").status_code == 400
    with TestClient(create_app(kit, 8040), base_url="http://localhost:8040") as own:
        assert own.get("/api/posts").status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "http://localhost:3000"},
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
def test_other_websites_cannot_change_anything(web, headers):
    done = web.post("/api/posts", json={"idea": "A"}, headers=headers)
    assert done.status_code == 403
    assert web.get("/api/posts").json() == []


def test_the_own_page_can(web):
    headers = {"origin": HOME, "sec-fetch-site": "same-origin"}
    assert web.post("/api/posts", json={"idea": "A"}, headers=headers).status_code == 200


def test_a_form_of_another_site_is_not_read(web):
    text = json.dumps({"idea": "A"})
    done = web.post("/api/posts", content=text, headers={"content-type": "text/plain"})
    assert done.status_code == 422


def test_the_page_may_load_nothing_from_outside(web):
    headers = web.get("/").headers
    assert "default-src 'none'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert web.get("/api/posts").headers["cache-control"] == "no-store"


def test_every_address_of_the_screens_gives_the_page(kit, tmp_path):
    (tmp_path / "ui" / "assets").mkdir(parents=True)
    (tmp_path / "ui" / "index.html").write_text("<title>The page</title>")
    (tmp_path / "ui" / "assets" / "a.js").write_text("1")
    with TestClient(create_app(kit, 8040, tmp_path / "ui"), base_url=HOME) as web:
        for path in ("/", "/posts/3/draft", "/agent.db", "/../agent.db", "/assets/../../agent.db"):
            assert "The page" in web.get(path).text
        assert web.get("/assets/a.js").text == "1"
        assert web.get("/assets/none.js").status_code == 404


def test_without_the_built_screens_the_page_says_what_to_do(kit, tmp_path):
    with TestClient(create_app(kit, 8040, tmp_path / "none"), base_url=HOME) as web:
        assert "npm" in web.get("/").text


def test_a_new_private_name_counts_for_the_searches_of_a_running_post(web, kit):
    web.put("/api/profile", json={"never_mention": ["Acme"]})
    assert kit.search.private_names == ["Acme"]


def test_a_step_that_was_cut_off_does_not_look_alive(web, kit):
    id, _ = start(web)
    number = kit.store.start_step(id, "Decide what to do", "AI model", "", None)
    last = web.get(f"/api/posts/{id}/steps").json()[-1]
    assert (last["number"], last["ended"]) == (number, last["started"])
    assert "cut off" in last["error"]
    assert "cut off" in web.get(f"/api/posts/{id}/steps/{number}").json()["error"]


def test_the_last_event_comes_when_the_app_is_closed(kit):
    app = create_app(kit, 8040)
    with TestClient(app, base_url=HOME) as client:
        id, _ = start(client)
        app.state.is_closing = lambda: True
        with kit.store.hold(id), client.stream("GET", f"/api/posts/{id}/live") as events:
            assert len([x for x in events.iter_lines() if x]) == 1


def test_status_names_the_search_engines(web):
    assert web.get("/api/status").json()["search"]["engines"] == []
