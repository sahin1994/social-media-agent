"""What an independent review of the agent found. Each test holds the input that broke it."""

import pytest
from test_graph import ANSWERS, FACT, OPENINGS, PAGES, STUDY, Brain, Engine, build  # noqa: F401

from social_agent import build as parts
from social_agent.check import Verdict
from social_agent.claims import split_draft
from social_agent.model import ModelError, OllamaModel
from social_agent.profile import Profile, find_names
from social_agent.research import Action
from social_agent.review import ReplyError
from social_agent.search import Search, SearchBlocked
from social_agent.sources import read_source
from social_agent.store import Store
from social_agent.web import SourceBlocked, _is_public, check_address
from social_agent.writing import Draft

POLL = "In a poll, 90% of developers quit."


def results(waiting):
    return {c["text"]: c["result"] for c in waiting.data["claims"]}


def written(build, body, answers=("I saw it last week.",), links=(STUDY,), engine=None):  # noqa: F811
    agent = build(Brain(body=body), engine)
    run, _ = agent.start("Agents repeat fixes", links=links)
    return agent, run, agent.go_on(run, {"answers": list(answers)})


# 1. "Use the source's words" settled the next claim too


@pytest.mark.parametrize(
    "said", ["I saw it last week", "i saw it last week.", "i saw it last week"]
)
@pytest.mark.parametrize("body", [f"I saw it every day. {POLL}", "I saw it every day."])
def test_the_persons_words_never_swallow_another_claim(build, said, body):  # noqa: F811
    agent, run, _ = written(build, body, [said, ""])
    state = agent._graph.get_state({"configurable": {"thread_id": run}}).values["post"]
    number = [c["text"] for c in state["claims"]].index("I saw it every day.") + 1
    state["claims"][number - 1].update(
        result="Doesn't match", quotes=[{"text": said, "source_id": "you", "page": 2}]
    )
    agent._graph.update_state(
        {"configurable": {"thread_id": run}}, {"post": state}, as_node="check_next"
    )
    agent._graph.invoke(None, {"configurable": {"thread_id": run}})
    waiting = agent.go_on(run, {"do": "settle", "claim": number, "how": "source"})
    assert results(waiting)["I saw it last week."] == "Your words"
    if POLL in body:
        assert results(waiting)[POLL] == "Not found"
        with pytest.raises(ReplyError):
            agent.go_on(run, {"do": "approve"})


# 2. A part of an answer can mean the opposite


@pytest.mark.parametrize(
    "answer", ["I don't think I saved time", "I doubt I saved time.", "I saved time?"]
)
def test_a_part_of_an_answer_is_not_what_the_person_said(build, answer):  # noqa: F811
    _, _, waiting = written(build, "It changed. I saved time.", [answer])
    assert results(waiting)["I saved time."] == "Doesn't match"


def test_an_outside_fact_is_checked_even_if_the_person_typed_it(build):  # noqa: F811
    agent, run, waiting = written(build, FACT)
    typed = "We all know that Python is faster than Rust."
    waiting = agent.go_on(run, {"do": "edit", "text": f"{waiting.data['text']} {typed}"})
    assert results(waiting)[typed] == "Not found"


# 3 and 4. Pages of an earlier claim


CLOSED, OPEN = "https://example.com/closed", "https://example.com/open"
TWO = "In a test, 71% of people agreed. In a poll, 90% of developers quit."


def test_a_blocked_page_stays_blocked_for_the_next_claim(build):  # noqa: F811
    _, _, waiting = written(build, TWO, engine=Engine([CLOSED], [CLOSED]))
    assert [c["result"] for c in waiting.data["claims"][-2:]] == ["Couldn't check"] * 2


def test_a_page_read_for_one_claim_can_support_the_next(build, monkeypatch):  # noqa: F811
    monkeypatch.setitem(PAGES, OPEN, "We ask 900 people. 62% of failed runs repeated a fix. " * 3)
    body = f"OpenAI agreed with it. {FACT}"  # the page says nothing about the first claim
    _, _, waiting = written(build, body, links=(), engine=Engine([OPEN], [OPEN]))
    assert results(waiting)[FACT] == "Supported"
    assert build.fetched == [OPEN]


# 5. One bad answer of the model blocked the run for good


class Stubborn(Brain):
    def __init__(self, bad, **more):
        super().__init__(**more)
        self.bad = bad

    def ask(self, prompt, answer):
        if answer.__name__ == self.bad:
            raise ModelError("no usable answer")
        return super().ask(prompt, answer)


@pytest.mark.parametrize("bad", ["SectionNotes", "Questions", "Kinds", "Compared", "Findings"])
def test_a_bad_answer_of_the_model_does_not_block_the_run(build, bad):  # noqa: F811
    agent = build(Stubborn(bad, body=f"I saw it then.\n\n{FACT}"))
    run, waiting = agent.start("Agents repeat fixes", links=[STUDY])
    assert waiting.data["questions"]
    waiting = agent.go_on(run, ANSWERS)
    assert waiting.kind == "review"
    # What could not be judged is never taken as true
    if bad in ("Compared", "Findings"):
        assert waiting.data["open"]


def test_two_openings_are_enough_to_go_on(build):  # noqa: F811
    brain = Brain()
    brain.draft = lambda _: Draft(openings=OPENINGS[:2], body=FACT)
    agent = build(brain)
    run, _ = agent.start("Agents", links=[STUDY])
    assert agent.go_on(run, ANSWERS).data["openings"] == OPENINGS[:2]


def test_a_very_long_idea_or_answer_is_refused_at_once(build):  # noqa: F811
    agent = build(Brain())
    with pytest.raises(ReplyError, match="long"):
        agent.start("x" * 5000)
    run, _ = agent.start("Agents", links=[STUDY])
    with pytest.raises(ReplyError, match="long"):
        agent.go_on(run, {"answers": ["x" * 5000]})
    assert agent.waiting(run).kind == "answers"


# 6. Strange addresses and pages


@pytest.mark.parametrize("url", ["http://example..com/study", f"http://{'a' * 64}.com"])
def test_an_impossible_address_is_refused_with_a_reason(url):
    with pytest.raises(SourceBlocked, match="not a web address"):
        check_address(url)


def test_a_page_that_breaks_the_reader_is_a_blocked_page(build, monkeypatch):  # noqa: F811
    def broken(*args):
        raise LookupError("'hex' is not a text encoding")

    monkeypatch.setattr("social_agent.research.read_source", broken)
    agent = build(Brain())
    _, waiting = agent.start("Agents", links=[STUDY])
    assert waiting.kind == "answers"
    assert callable(read_source)


# 7 and 8. Private names


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("Acme", "#AcmeCorp"),
        ("Acme", "the ACMECorp team"),
        ("Acme", "two Acmes"),
        ("O'Brien", "Mr O\u2019Brien"),
        ("O\u2019Brien", "O'Brien"),
        ("Acme-Corp", "Acme Corp"),
        ("AcmeCorp", "Acme Corp"),
        ("AcmeCorp", "acmecorp"),
        ("iphone", "an iPhone"),
        ("José", "Jose said"),
        ("Jose", "José said"),
    ],
)
def test_a_private_name_is_found_in_other_forms(name, text):
    assert find_names(text, [name]) == [name]


@pytest.mark.parametrize(
    ("name", "text"),
    [("Isa", "This is a test"), ("Ann", "an annual report"), ("C++", "I like C"), ("Has", "ha")],
)
def test_other_words_are_not_private_names(name, text):
    assert find_names(text, [name]) == []


def test_the_name_is_looked_for_before_the_search_is_cut(tmp_path):
    engine = Engine()
    store = Store(tmp_path / "x.db")
    search = Search(store, [engine], ["Acme Corp"], sleep=lambda _: None)
    from social_agent.profile import PrivateName

    with pytest.raises(PrivateName):
        search.run(store.new_run("x").id, "a" * 294 + " Acme Corp", 5)
    assert engine.asked == []


def test_the_model_never_sees_the_private_list(build):  # noqa: F811
    prompts = []

    class Watched(Brain):
        def ask(self, prompt, answer):
            prompts.append(prompt)
            return super().ask(prompt, answer)

    actions = [Action(why="", tool="search_web", query="the acme case")]
    agent = build(Watched(actions), profile=Profile(never_mention=["ACME"]))
    agent.start("Agents", links=["https://example.com/acme"])
    assert not any("ACME" in p for p in prompts)


# 9. The questions to the model never go through a proxy


def test_the_model_is_asked_directly():
    assert OllamaModel("x")._client.trust_env is False


# 11. Correcting a comma is not a confession


def test_a_small_correction_does_not_make_an_invented_experience_true(build):  # noqa: F811
    agent, run, waiting = written(build, "I saw it on 12 projects , last week.", [""])
    text = waiting.data["text"]
    waiting = agent.go_on(run, {"do": "edit", "text": text.replace(" ,", "")})
    assert results(waiting)["I saw it on 12 projects last week."] == "Doesn't match"
    waiting = agent.go_on(run, {"do": "edit", "text": text.replace("12", "three")})
    assert results(waiting)["I saw it on three projects , last week."] == "Your words"


# Smaller things


def test_an_edit_that_changes_nothing_keeps_the_approval(build):  # noqa: F811
    agent, run, waiting = written(build, FACT)
    agent.go_on(run, {"do": "approve"})
    assert agent.go_on(run, {"do": "edit", "text": waiting.data["text"] + "\n"}).data["approved"]


def test_a_decision_about_an_older_text_is_refused(build):  # noqa: F811
    agent, run, waiting = written(build, FACT)
    old = waiting.data["text"]
    agent.go_on(run, {"do": "open_with", "number": 2})
    with pytest.raises(ReplyError, match="changed"):
        agent.go_on(run, {"do": "approve", "shown": old})


def test_claims_can_be_checked_again_when_the_search_works(build):  # noqa: F811
    engine = Engine()
    engine.is_on = False
    agent, run, waiting = written(build, POLL, engine=engine)
    assert results(waiting)[POLL] == "Couldn't check"
    engine.is_on = True
    assert results(agent.go_on(run, {"do": "check_again"}))[POLL] == "Not found"


def test_a_link_given_twice_is_read_once(build):  # noqa: F811
    agent = build(Brain())
    run, _ = agent.start("Agents", links=[STUDY, STUDY], own_links=[STUDY])
    assert [s.name for s in agent.store.steps(run)].count("Take notes") == 1


def test_another_way_to_write_the_number_is_the_same_run(build):  # noqa: F811
    agent = build(Brain())
    agent.start("Agents", links=[STUDY])
    assert agent.go_on("01").kind == "answers"
    assert build.fetched == [STUDY]


def test_a_guess_is_marked_once(build):  # noqa: F811
    agent, run, _ = written(build, POLL)
    waiting = agent.go_on(run, {"do": "settle", "claim": 2, "how": "guess"})
    assert split_draft(waiting.data["text"])[-1] == f"My guess: {POLL}"
    assert "My guess: My guess" not in waiting.data["text"]


@pytest.mark.parametrize("ip", ["64:ff9b::c0a8:101", "::7f00:1", "fec0::1"])
def test_old_and_translated_addresses_are_not_public(ip):
    assert not _is_public(ip)


def test_only_the_owner_can_read_what_is_kept(tmp_path):
    shared = tmp_path / "home"
    shared.mkdir(mode=0o755)
    Store(shared / "agent.db").new_run("x")
    assert {f.stat().st_mode & 0o077 for f in shared.iterdir()} == {0}


def test_verdicts_are_still_the_five_of_the_design():
    assert len(Verdict) == 5
    assert issubclass(SearchBlocked, Exception)
    assert parts.MODEL


# What the first run with real searches showed


def test_two_searches_in_a_row_are_followed_by_reading(build):  # noqa: F811
    searches = [Action(why="", tool="search_web", query=f"agents {i}") for i in range(6)]
    engine = Engine([STUDY, "https://example.com/other"], [], [], [])
    agent = build(Brain(searches), engine)
    run, _ = agent.start("Agents")
    names = [s.name for s in agent.store.steps(run) if s.kind == "search and reading"]
    assert names[:3] == ["Search the web", "Search the web", "Open pages"]
    assert set(build.fetched) == {STUDY, "https://example.com/other"}
    decided = [s.output for s in agent.store.steps(run) if s.name == "Decide what to do"]
    assert decided[2]["instead_of"] == "agents 2"


def test_an_engine_that_refuses_gets_an_hour_of_rest(tmp_path):
    google, yahoo = Engine(SearchBlocked("Google refused")), Engine(["https://a.com"], [STUDY])
    google.name, yahoo.name, yahoo.site = "Google", "Yahoo", "yahoo.com"
    now = [1_000_000.0]
    store = Store(tmp_path / "x.db")
    search = Search(store, [google, yahoo], clock=lambda: now[0], sleep=lambda _: None)
    run, sent = store.new_run("x").id, []
    search.run(run, "one", 9, lambda site, _: sent.append(site))
    found = search.run(run, "two", 9, lambda site, _: sent.append(site))
    assert sent == ["google.com", "yahoo.com", "yahoo.com"]
    assert "Google" in found.note
    now[0] += 3700
    search.run(run, "three", 9)
    assert google.asked == ["one", "three"]


def test_the_only_engine_is_asked_even_if_it_refused(tmp_path):
    google = Engine(SearchBlocked("Google refused"), [STUDY])
    store = Store(tmp_path / "x.db")
    search = Search(store, [google], sleep=lambda _: None)
    run = store.new_run("x").id
    with pytest.raises(SearchBlocked):
        search.run(run, "one", 9)
    assert search.run(run, "two", 9).results
