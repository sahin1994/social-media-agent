import json
import os

import httpx
import pytest

from social_agent.check import Finding, Findings
from social_agent.claims import Kinds, Labeled
from social_agent.graph import Agent, Stopped, _links
from social_agent.model import ModelError, ModelUnavailable
from social_agent.own_words import Compared
from social_agent.profile import Profile
from social_agent.research import Action, Picked, SectionNotes
from social_agent.review import ReplyError
from social_agent.search import Result, Search, SearchBlocked
from social_agent.store import Store
from social_agent.web import open_client
from social_agent.writing import Changed, ChangedSentence, Draft, Questions

STUDY = "https://example.com/study"
FACT = "In a study, 62% of failed runs repeated a fix."
PAGES = {
    STUDY: "We follow 1,214 agent runs. 62% of failed runs repeated a fix. " + "More text. " * 9,
    "https://example.com/other": "This page is about cooking and nothing else at all. " * 5,
}
OPENINGS = ["Agents repeat fixes.", "Fixes come back.", "Ever seen a fix twice?"]


class Brain:
    """Answers every kind of question by a simple rule, like a very small model."""

    name, on_call = "brain", None

    def __init__(self, actions=(), body=f"I saw it last week.\n\n{FACT}"):
        self.actions, self.body, self.asked, self.fail_at = list(actions), body, [], None

    def ask(self, prompt, answer):
        self.asked.append(answer.__name__)
        if self.fail_at == len(self.asked):
            raise ModelUnavailable("Is Ollama running?")
        return getattr(self, answer.__name__.lower())(prompt)

    def action(self, _):
        return self.actions.pop(0) if self.actions else Action(why="Enough", tool="finish")

    def sectionnotes(self, prompt):
        useful = "62%" in prompt.split("<source>")[1]
        notes = [Picked(sentences=[2])] if useful else []
        return SectionNotes(why="It counts runs" if useful else "It is about cooking", notes=notes)

    def questions(self, _):
        return Questions(questions=["Did you see it?", "What do you think?"])

    def draft(self, _):
        return Draft(openings=OPENINGS, body=self.body)

    def kinds(self, prompt):
        lines = [x for x in prompt.split("The post:")[1].splitlines() if x.startswith("[")]
        kinds = ["own" if " I " in x else "fact" if "%" in x else "other" for x in lines]
        return Kinds(sentences=[Labeled(number=i, kind=k) for i, k in enumerate(kinds, 1)])

    def compared(self, prompt):
        said = "last week" in prompt.split("<said>")[1].split("</said>")[0]
        return Compared(sentences=[2], new_words="", answer="yes" if said else "no")

    def findings(self, prompt):
        claim = prompt.rsplit("Claim: ", 1)[1]
        for line in prompt.splitlines():
            if "%" in claim and line.startswith("[") and "62% of failed" in line:
                number = int(line[1 : line.index("]")])
                return Findings(
                    findings=[Finding(sentences=[number], difference="", relation="same")]
                )
        return Findings(findings=[])


class Engine:
    name, site = "Google", "google.com"

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    is_on = True

    def is_ready(self):
        return self.is_on

    def search(self, query):
        self.asked.append(query)
        reply = self.replies.pop(0) if self.replies else []
        if isinstance(reply, Exception):
            raise reply
        return [Result(title="T", url=u, snippet="s") for u in reply]


SEARCH = Action(why="I need a study", tool="search_web", query="agents repeat fixes")
READ = Action(why="It looks right", tool="read_pages", results=[1])


@pytest.fixture
def build(tmp_path):
    fetched = []

    def page(request):
        fetched.append(str(request.url))
        text = PAGES.get(str(request.url))
        kind = {"content-type": "text/plain"}
        return httpx.Response(200, text=text, headers=kind) if text else httpx.Response(403)

    def make(brain, engine=None, profile=None):
        store = Store(tmp_path / "agent.db")
        profile = profile or Profile()
        search = Search(store, [engine or Engine()], profile.never_mention, sleep=lambda _: None)
        web = open_client(httpx.MockTransport(page))
        return Agent(store, brain, search, web, profile)

    make.fetched = fetched
    return make


ANSWERS = {"answers": ["I saw it last week.", ""]}


def test_from_an_idea_to_an_approved_post(build):
    engine = Engine([STUDY, "https://example.com/other"])
    agent = build(Brain([SEARCH, READ]), engine)
    run, waiting = agent.start("Agents repeat fixes")
    assert (waiting.kind, waiting.data["questions"]) == (
        "answers", ["Did you see it?", "What do you think?"],
    )  # fmt: skip
    assert agent.store.run(run).state == "waiting for answers"

    waiting = agent.go_on(run, ANSWERS)
    assert waiting.kind == "review"
    assert waiting.data["text"] == f"{OPENINGS[0]}\n\nI saw it last week.\n\n{FACT}"
    assert [c["result"] for c in waiting.data["claims"]] == [None, "Your words", "Supported"]
    assert waiting.data["sources"] == [{"title": "T", "url": STUDY}]
    assert waiting.data["open"] == []

    waiting = agent.go_on(run, {"do": "approve"})
    assert waiting.data["approved"]
    assert waiting.data["sources"] == [{"title": "T", "url": STUDY}]
    assert waiting.data["final"] == f"{waiting.data['text']}\n\nSources:\n- T: {STUDY}"
    assert agent.store.run(run).approved_text == waiting.data["final"]
    assert engine.asked == ["agents repeat fixes"]


def test_every_step_is_recorded_with_what_left_the_computer(build):
    agent = build(Brain([SEARCH, READ]), Engine([STUDY]))
    run, _ = agent.start("Agents repeat fixes")
    agent.go_on(run, ANSWERS)
    steps = agent.store.steps(run)
    assert [s.name for s in steps] == [
        "Decide what to do", "Search the web", "Decide what to do", "Open pages", "Take notes",
        "Decide what to do", "Write questions", "Your answers", "Write the draft",
        "List the claims", "Check a claim", "Check a claim",
    ]  # fmt: skip
    sent = [x for s in steps for x in s.sent]
    assert sent == [
        {"site": "google.com", "words": "agents repeat fixes"},
        {"site": "example.com", "words": STUDY},
    ]
    assert all(s.ended and not s.error for s in steps)


@pytest.mark.parametrize("stop_at", range(1, 11))
def test_a_run_that_was_stopped_anywhere_carries_on(build, stop_at):
    brain = Brain([SEARCH, READ])
    brain.fail_at = stop_at
    engine = Engine([STUDY])
    agent = build(brain, engine)

    def step(agent, run=None, reply=None):
        """One command of the person. If it stops, they start the program again."""
        try:
            return agent.go_on(run, reply) if run else agent.start("Agents repeat fixes")[1]
        except Stopped:
            pass
        assert "Ollama" in agent.store.run("1").note
        return build(brain, engine).go_on("1")

    waiting = step(agent)
    assert waiting.kind == "answers"
    waiting = step(build(brain, engine), "1", ANSWERS)
    assert [c["result"] for c in waiting.data["claims"]] == [None, "Your words", "Supported"]
    assert engine.asked == ["agents repeat fixes"]  # nothing is sent twice
    assert build.fetched == [STUDY]


def test_links_are_read_first_and_own_links_can_show_an_experience(build):
    agent = build(Brain())
    _, waiting = agent.start("Agents repeat fixes", links=[STUDY])
    assert waiting.kind == "answers"
    assert build.fetched == [STUDY]


def test_a_blocked_link_is_reported_and_makes_nothing_found_uncertain(build):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    agent = build(brain, Engine([]))
    run, _ = agent.start("Agents", links=[STUDY, "https://example.com/closed"])
    waiting = agent.go_on(run, ANSWERS)
    claim = waiting.data["claims"][-1]
    assert claim["result"] == "Couldn't check"
    assert "403" in claim["reason"]


def test_a_claim_with_no_match_gets_a_new_search_and_not_found_if_all_worked(build):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    engine = Engine(["https://example.com/other"])
    agent = build(brain, engine)
    run, _ = agent.start("Agents", links=[STUDY])
    waiting = agent.go_on(run, ANSWERS)
    assert waiting.data["claims"][-1]["result"] == "Not found"
    assert engine.asked == ["In a test, 71% of people agreed."]
    assert waiting.data["open"] == [3]


def test_a_refused_search_never_becomes_not_found(build):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    agent = build(brain, Engine(SearchBlocked("Google refused")))
    run, _ = agent.start("Agents", links=[STUDY])
    claim = agent.go_on(run, ANSWERS).data["claims"][-1]
    assert (claim["result"], claim["reason"]) == ("Couldn't check", "Google refused")


def test_the_research_ends_at_once_when_the_search_service_is_off(build):
    engine = Engine()
    engine.is_on = False
    searches = [Action(why="", tool="search_web", query=f"agents {i}") for i in range(9)]
    agent = build(Brain(searches), engine)
    run, waiting = agent.start("Agents")
    assert waiting.kind == "answers"
    assert agent.model.asked.count("Action") == 1
    [step] = [s for s in agent.store.steps(run) if s.name == "Search the web"]
    assert step.sent == []
    assert "not running" in step.output["blocked"]


def test_an_invented_experience_cannot_be_approved_when_all_questions_are_skipped(build):
    agent = build(Brain())
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    waiting = agent.go_on(run, {"answers": ["", " "]})
    own = waiting.data["claims"][1]
    assert (own["text"], own["result"]) == ("I saw it last week.", "Doesn't match")
    assert any("I or we" in p for p in waiting.data["problems"])
    with pytest.raises(ReplyError, match="open"):
        agent.go_on(run, {"do": "approve"})


def test_only_what_changed_is_checked_again_and_the_approval_is_gone(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    text = agent.go_on(run, ANSWERS).data["text"]
    agent.go_on(run, {"do": "approve"})
    brain.asked.clear()
    waiting = agent.go_on(run, {"do": "edit", "text": text + " I like that number."})
    assert brain.asked == ["Kinds"]
    assert not waiting.data["approved"]
    assert agent.store.run(run).approved_text is None
    # The person typed it, so it is theirs
    assert waiting.data["claims"][-1]["result"] == "Your words"


def test_another_opening_is_checked_with_the_line_that_leans_on_it(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    agent.go_on(run, ANSWERS)
    brain.asked.clear()
    waiting = agent.go_on(run, {"do": "open_with", "number": 2})
    assert waiting.data["text"].startswith(OPENINGS[1])
    # The study is not asked again, and exact words of the person need no model
    assert brain.asked == ["Kinds"]


@pytest.mark.parametrize("how", ["remove", "guess", "checked"])
def test_settling_a_claim_asks_no_model(build, how):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    agent = build(brain)
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    assert agent.go_on(run, ANSWERS).data["open"] == [3]
    brain.asked.clear()
    steps = len(agent.store.steps(run))
    reply = {"do": "settle", "claim": 3, "how": how, "note": "I was there"}
    assert agent.go_on(run, reply).data["open"] == []
    assert brain.asked == []
    assert agent.go_on(run, {"do": "approve"}).data["approved"]
    assert [s.name for s in agent.store.steps(run)[steps:]].count("Your decision") == 2


def test_a_reply_that_cannot_be_used_leaves_the_run_as_it_was(build):
    agent = build(Brain())
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    with pytest.raises(ReplyError):
        agent.go_on(run, {"do": "approve"})  # the answers are still missing
    before = agent.go_on(run, ANSWERS)
    with pytest.raises(ReplyError):
        agent.go_on(run, {"do": "settle", "claim": 99, "how": "remove"})
    assert agent.waiting(run) == before


def test_private_names_are_never_searched_opened_or_approved(build):
    named = Action(why="", tool="search_web", query="agents at acme")
    engine = Engine(["https://example.com/acme"])
    profile = Profile(never_mention=["Acme"])
    brain = Brain([named, SEARCH, READ], body=f"I saw it last week at Acme.\n\n{FACT}")
    agent = build(brain, engine, profile)
    run, _ = agent.start("Agents repeat fixes", links=[STUDY])
    waiting = agent.go_on(run, ANSWERS)
    assert engine.asked == ["agents repeat fixes"]
    assert build.fetched == [STUDY]
    assert waiting.data["names"] == ["Acme"]
    with pytest.raises(ReplyError, match="Acme"):
        agent.go_on(run, {"do": "approve"})


def test_with_nothing_to_write_from_the_run_ends_with_a_reason(build):
    agent = build(Brain([SEARCH]), Engine([]))
    run, waiting = agent.start("Agents")
    assert waiting.kind == "answers"
    assert agent.go_on(run, {"answers": []}) is None
    assert agent.store.run(run).state == "failed"
    assert "nothing to write from" in agent.store.run(run).note


def test_the_research_stops_when_the_model_keeps_asking_for_nonsense(build):
    nonsense = Action(why="", tool="read_pages", results=[5])
    agent = build(Brain([nonsense] * 20))
    _, waiting = agent.start("Agents")
    assert waiting.kind == "answers"
    assert agent.model.asked.count("Action") == 2


def test_the_research_never_goes_on_forever(build):
    searches = [Action(why="", tool="search_web", query=f"agents {i}") for i in range(30)]
    engine = Engine()
    agent = build(Brain(searches), engine)
    agent.start("Agents")
    assert len(engine.asked) == 6


def test_a_deleted_run_leaves_nothing_behind(build, tmp_path):
    agent = build(Brain())
    run, _ = agent.start("A secret idea", links=[STUDY])
    agent.delete(run)
    assert agent.store.runs() == []
    agent.store.close()
    kept = b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    assert b"secret idea" not in kept


@pytest.mark.parametrize(
    ("idea", "links"), [(" ", []), ("Agents", ["file:///etc/passwd"]), ("Agents", [STUDY] * 6)]
)
def test_a_start_that_cannot_work_makes_no_run(build, idea, links):
    agent = build(Brain())
    with pytest.raises(ReplyError):
        agent.start(idea, links=links)
    assert agent.store.runs() == []


def test_nothing_is_traced_to_a_company(monkeypatch):
    from langsmith.utils import tracing_is_enabled

    monkeypatch.setitem(os.environ, "LANGSMITH_TRACING", "true")
    assert not tracing_is_enabled()


def test_what_a_reply_shows_can_be_sent_as_json(build):
    agent = build(Brain())
    run, waiting = agent.start("Agents repeat fixes", links=[STUDY])
    json.dumps(waiting.model_dump())
    json.dumps(agent.go_on(run, ANSWERS).model_dump())


# For the screens


def test_look_tells_what_a_run_is_doing(build):
    brain = Brain()
    agent = build(brain)
    run = agent.new("Agents", [STUDY])
    assert agent.look(run)["doing"] == "stopped"
    agent.go_on(run)
    seen = agent.look(run)
    assert (seen["doing"], seen["wants"]) == ("waiting", "answers")
    assert seen["questions"] == ["Did you see it?", "What do you think?"]
    [source] = seen["sources"]
    assert (source["url"], source["why"], source["own"]) == (STUDY, "It counts runs", False)
    with agent.store.hold(run):
        assert agent.look(run)["doing"] == "running"
    agent.go_on(run, ANSWERS)
    seen = agent.look(run)
    assert seen["wants"] == "review"
    assert seen["answers"] == ["I saw it last week."]
    assert seen["post"]["open"] == []


def test_the_draft_can_be_read_while_its_claims_are_checked(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])

    def broken(_):
        raise ModelUnavailable("Is Ollama running?")

    brain.findings = broken  # the check of the fact, after the check of the experience
    with pytest.raises(Stopped):
        agent.go_on(run, ANSWERS)
    seen = agent.look(run)
    assert (seen["doing"], seen["wants"]) == ("stopped", "")
    assert seen["post"]["text"].startswith(OPENINGS[0])
    assert [c["result"] for c in seen["post"]["claims"]] == [None, "Your words", None]


def test_only_an_approved_post_can_be_marked_as_published(build):
    agent = build(Brain())
    run, _ = agent.start("Agents", [STUDY])
    agent.go_on(run, ANSWERS)
    with pytest.raises(ReplyError, match="Approve"):
        agent.published(run)
    agent.go_on(run, {"do": "approve"})
    agent.published(run)
    agent.published(run)  # a second click changes nothing
    assert agent.store.run(run).state == "published"
    agent.go_on(run, {"do": "open_with", "number": 2})
    assert agent.store.run(run).state == "in review"


def test_a_source_can_be_added_while_the_questions_wait(build):
    agent = build(Brain())
    run, _ = agent.start("Agents")
    agent.store.keep_answers(run, ["Half an answer"])
    waiting = agent.go_on(run, {"links": [STUDY]})
    assert waiting.kind == "answers"
    assert waiting.data["questions"] == ["Did you see it?", "What do you think?"]
    seen = agent.look(run)
    assert [s["url"] for s in seen["sources"]] == [STUDY]
    assert seen["kept_answers"] == ["Half an answer"]
    waiting = agent.go_on(run, ANSWERS)
    assert waiting.data["claims"][2]["result"] == "Supported"
    assert agent.look(run)["kept_answers"] == []


@pytest.mark.parametrize("links", [[], ["file:///etc/passwd"], [STUDY] * 7, "https://a.com", [1]])
def test_a_source_that_cannot_be_added_changes_nothing(build, links):
    agent = build(Brain())
    run, _ = agent.start("Agents")
    with pytest.raises(ReplyError):
        agent.go_on(run, {"links": links})
    assert agent.waiting(run).kind == "answers"


def test_an_added_source_that_is_blocked_is_told(build):
    agent = build(Brain())
    run, _ = agent.start("Agents")
    agent.go_on(run, {"links": ["https://example.com/gone"]})
    assert "refused" in agent.look(run)["blocked"][0]


CHANGED = "Fixes return.\n\nI saw it last week.\n\nIn a study, 70% of failed runs repeated a fix."


def test_a_change_is_written_and_only_new_sentences_are_checked(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    before = agent.go_on(run, ANSWERS).data
    new = "In a study, 70% of failed runs repeated a fix."
    brain.changedsentence = lambda prompt: ChangedSentence(text=new)
    data = agent.go_on(run, {"do": "change", "ask": "Make it shorter", "claim": 3}).data
    assert data["text"] == before["text"].replace(FACT, new)
    assert data["claims"][1]["result"] == "Your words"
    assert data["claims"][2]["result"] == "Doesn't match"
    assert data["typed"] == ["Make it shorter"]
    assert agent.go_on(run, {"do": "undo"}).data["text"] == before["text"]


def test_a_change_of_the_whole_post(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    agent.go_on(run, ANSWERS)
    brain.changed = lambda prompt: Changed(text=CHANGED)
    assert agent.go_on(run, {"do": "change", "ask": "Shorter"}).data["text"] == CHANGED


def test_a_change_the_model_cannot_make_leaves_the_text(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    before = agent.go_on(run, ANSWERS).data

    def broken(_):
        raise ModelError("It did not answer")

    brain.changed = broken
    data = agent.go_on(run, {"do": "change", "ask": "Make it shorter"}).data
    assert data["text"] == before["text"]
    assert "did not answer" in data["not_changed"]


@pytest.mark.parametrize(
    "reply", [{"ask": " "}, {"ask": "x" * 501}, {}, {"ask": "Shorter", "claim": 99}]
)
def test_a_change_that_makes_no_sense_is_refused(build, reply):
    agent = build(Brain())
    run, _ = agent.start("Agents", [STUDY])
    agent.go_on(run, ANSWERS)
    with pytest.raises(ReplyError):
        agent.go_on(run, {"do": "change", **reply})


def test_a_removed_sentence_of_the_model_stays_the_models(build):
    invented = "I tested it on forty repos."
    agent = build(Brain(body=f"I saw it last week. {invented}\n\n{FACT}"))
    run, _ = agent.start("Agents", [STUDY])
    data = agent.go_on(run, ANSWERS).data
    number = [c["text"] for c in data["claims"]].index(invented) + 1
    left = agent.go_on(run, {"do": "settle", "claim": number, "how": "remove"}).data["text"]
    data = agent.go_on(run, {"do": "edit", "text": f"{left} {invented}"}).data
    assert data["typed"] == []


def test_a_source_that_is_there_already_is_not_added_twice(build):
    agent = build(Brain())
    run, _ = agent.start("Agents", [STUDY])
    with pytest.raises(ReplyError, match="already"):
        agent.go_on(run, {"links": [STUDY]})


def test_a_change_that_failed_is_told_apart_from_the_notes_and_forgotten_later(build):
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    before = agent.go_on(run, ANSWERS).data
    brain.changed = lambda _: Changed(text=before["text"])
    data = agent.go_on(run, {"do": "change", "ask": "Shorter"}).data
    assert "changed nothing" in data["not_changed"]
    assert data["problems"] == before["problems"]
    assert agent.go_on(run, {"do": "cite", "where": "none"}).data["not_changed"] == ""


def test_the_same_study_on_one_site_is_listed_once():
    pages = [
        {"title": "Small Models - arXiv.org", "url": "https://arxiv.org/pdf/1"},
        {"title": "[2506.02153] Small models", "url": "https://arxiv.org/abs/1"},
        {"title": "Small models", "url": "https://example.com/1"},
    ]
    assert [p["url"] for p in _links(pages)] == [pages[0]["url"], pages[2]["url"]]
