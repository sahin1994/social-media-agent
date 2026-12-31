"""Suggestions next to a post: asked for, taken, left, and never in the way."""

import pytest
from test_app import kit, reply_to, start, web  # noqa: F401
from test_graph import ANSWERS, FACT, OPENINGS, STUDY, Brain, build  # noqa: F401
from test_versions import review, told  # noqa: F401

from social_agent.model import ModelError
from social_agent.own_words import Compared
from social_agent.review import ReplyError
from social_agent.suggest import Changes, NewSentence, Request, Versions

NEW = "In a study, 62% of failed runs had the same fix again."
WRONG = "In a study, 70% of failed runs repeated a fix."


@pytest.fixture
def ask(review):  # noqa: F811
    """Ask for a suggestion, with what the model writes."""
    review.brain.versions = lambda _: Versions(versions=[NEW, WRONG])

    def suggest(how="plainer", sentences=(3,), **more):
        now = review.agent.look(review.run)["post"]["text"]
        given = {"text": now, "shown": now, **more}
        asked = Request(how=how, sentences=list(sentences), **given)
        return review.agent.suggest(review.run, asked)

    return suggest


def take(review, suggestion, *picks, **more):  # noqa: F811
    return review(do="accept", suggestion=suggestion.id, picks=[list(p) for p in picks], **more)


def saved(review):  # noqa: F811
    return review.agent.look(review.run)["suggestion"]


def test_a_suggestion_changes_nothing_until_it_is_taken(review, ask):  # noqa: F811
    before = review(do="approve")
    suggestion = ask("ask", ask="In other words")
    assert suggestion.state == "ready"
    after = review.agent.look(review.run)
    assert after["post"] == before
    assert after["suggestion"]["changes"][0]["versions"][0]["text"] == NEW
    assert [v["state"] for v in after["suggestion"]["changes"][0]["versions"]] == ["fits", "look"]
    assert after["doing"] == "waiting"


def test_taking_a_version_that_fits_needs_no_new_check(review, ask):  # noqa: F811
    first = review(do="approve")
    suggestion = ask("ask", ask="In other words")
    review.brain.asked.clear()
    data = take(review, suggestion, (0, 0))
    assert data["text"] == first["text"].replace(FACT, NEW)
    assert data["claims"][2]["result"] == "Supported"
    assert (data["approved"], data["open"]) == (False, [])
    assert review.brain.asked == ["Kinds"] or review.brain.asked == []
    assert told(data)[-1] == (2, 1, "Changed as you asked: In other words")
    assert saved(review) is None
    assert review(do="undo")["text"] == first["text"]


def test_a_version_that_does_not_fit_stays_open_after_it_was_taken(review, ask):  # noqa: F811
    data = take(review, ask("ask", ask="More"), (0, 1))
    assert WRONG in data["text"]
    assert data["open"] == [3]


def test_what_the_person_asked_for_are_their_words(review, ask):  # noqa: F811
    assert take(review, ask("ask", ask="It was in May"), (0, 0))["typed"] == ["It was in May"]


def test_a_view_is_theirs_with_the_reason_they_gave(review, ask):  # noqa: F811
    data = review(do="edit", text=f"{OPENINGS[0]} Tools make people slower at work.")
    review.brain.versions = lambda _: Versions(versions=["I fear tools make people slower."])
    review.brain.compared = lambda _: Compared(sentences=[1], new_words="", answer="yes")
    review(do="edit", text=f"{OPENINGS[0]} In a poll, 90% quit.")
    suggestion = ask("view", (2,), why="I saw it at work")
    data = take(review, suggestion, (0, 0))
    assert data["claims"][1]["settled"] == "guess"
    assert data["claims"][1]["note"] == "I saw it at work"
    assert "I saw it at work" in data["typed"]
    assert data["open"] == []


def test_unsaved_typing_is_part_of_the_same_version(review, ask):  # noqa: F811
    first = review(do="cite", where="none")["text"]
    typed = f"Mine is new here. {first}"
    data = take(review, ask("ask", (4,), ask="More", text=typed), (0, 0), text=f"{typed} Bye.")
    assert data["text"] == f"Mine is new here. {first} Bye.".replace(FACT, NEW)
    assert [v for v, *_ in told(data)] == [1, 2]
    assert "Mine is new here." in data["typed"]


def test_a_sentence_that_was_changed_meanwhile_is_not_overwritten(review, ask):  # noqa: F811
    first = review(do="cite", where="none")["text"]
    suggestion = ask()
    with pytest.raises(ReplyError, match="changed meanwhile"):
        take(review, suggestion, (0, 0), text=first.replace("62%", "63%"))
    assert review.agent.look(review.run)["post"]["text"] == first


def test_the_changes_of_a_whole_post_are_taken_one_by_one_or_together(review, ask):  # noqa: F811
    review.brain.changes = lambda _: Changes(
        changes=[
            NewSentence(number=1, text="Fixes return."),
            NewSentence(number=2, text=""),
            NewSentence(number=3, text=NEW),
        ]
    )
    suggestion = ask("ask", (), ask="Shorter")
    data = take(review, suggestion, (2, 0))
    assert NEW in data["text"]
    assert [c["done"] for c in saved(review)["changes"]] == [False, False, True]
    with pytest.raises(ReplyError, match="gone"):
        take(review, suggestion, (2, 0))
    data = take(review, suggestion, (0, 0), (1, 0))
    assert data["text"] == f"Fixes return.\n\n{NEW}"
    assert saved(review) is None


@pytest.mark.parametrize(
    "more",
    [
        {"suggestion": "other"}, {"picks": []}, {"picks": [[0, 9]]}, {"picks": [[9, 0]]},
        {"picks": [[0]]}, {"picks": "all"}, {"picks": [[0, 0], [0, 1]]}, {"picks": [[0, "0"]]},
        {"picks": [[-1, 0]]}, {"text": 5}, {"shown": "Another text"},
    ],
)  # fmt: skip
def test_a_choice_that_makes_no_sense_changes_nothing(review, ask, more):  # noqa: F811
    suggestion = ask()
    before = review.agent.look(review.run)
    with pytest.raises(ReplyError):
        review(**{"do": "accept", "suggestion": suggestion.id, "picks": [[0, 0]], **more})
    assert review.agent.look(review.run) == before


def test_keeping_your_own_sentence_forgets_the_suggestion(review, ask):  # noqa: F811
    ask()
    review.agent.drop(review.run, 0)
    assert saved(review) is None


@pytest.mark.parametrize(
    "asked",
    [
        {"sentences": [99]}, {"sentences": [0]}, {"how": "ask"}, {"how": "ask", "ask": "x" * 501},
        {"how": "source"}, {"how": "view", "sentences": []}, {"text": "  "}, {"shown": "Old"},
        {"words": "not in it"}, {"how": "view", "sentences": [3], "why": "x" * 501},
    ],
)  # fmt: skip
def test_a_request_that_makes_no_sense_is_refused(review, ask, asked):  # noqa: F811
    with pytest.raises(ReplyError):
        ask(**{"how": "plainer", **asked})
    assert saved(review) is None


def test_a_model_that_writes_nothing_leaves_everything_as_it_was(review, ask):  # noqa: F811
    def broken(_):
        raise ModelError("It did not answer")

    before = review.agent.look(review.run)["post"]
    review.brain.versions = broken
    suggestion = ask()
    assert (suggestion.state, suggestion.problem) == ("failed", "It did not answer")
    assert review.agent.look(review.run)["post"] == before


def test_ollama_stops_while_versions_are_checked(review, ask):  # noqa: F811
    review.brain.asked.clear()
    review.brain.fail_at = 2
    suggestion = ask()
    assert suggestion.state == "ready"
    assert [v.state for v in suggestion.changes[0].versions] == ["unsure", "unsure"]
    assert "Ollama" in suggestion.problem
    review.brain.fail_at = None
    assert take(review, suggestion, (0, 0))["open"] == []  # now it was checked in full


def test_every_step_of_a_suggestion_can_be_inspected(review, ask):  # noqa: F811
    ask("ask", ask="In other words")
    steps = review.agent.store.steps(review.run)[-3:]
    assert [s.name for s in steps] == ["Suggest a change"] + ["Check a suggestion"] * 2
    assert all(s.ended and not s.sent for s in steps)


def test_a_suggestion_searches_nothing(review, ask):  # noqa: F811
    review.brain.versions = lambda _: Versions(versions=["In a study, most runs failed twice."])
    suggestion = ask("ask", ask="More")
    assert suggestion.changes[0].versions[0].state == "look"
    assert review.agent._searcher._engines[0].asked == []


def test_a_first_note_goes_away_when_it_is_no_longer_true(build):  # noqa: F811
    brain = Brain(body=f"I saw it last week. #agents\n\n{FACT}")
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    data = agent.go_on(run, ANSWERS).data
    assert data["problems"] == ["It has hashtags"]
    data = agent.go_on(run, {"do": "edit", "text": data["text"].replace(" #agents", "")}).data
    assert data["problems"] == []


MODEL_LINE = "I lost 40 hours to this myself."


@pytest.mark.parametrize("left", [True, False])
def test_a_line_from_a_card_is_not_the_persons_when_they_type_it(review, ask, left):  # noqa: F811
    review.brain.versions = lambda _: Versions(versions=[MODEL_LINE])
    ask("ask", ask="More")
    if left:
        review.agent.drop(review.run)
    text = review.agent.look(review.run)["post"]["text"]
    data = review(do="edit", text=f"{text} {MODEL_LINE}")
    assert MODEL_LINE not in data["typed"]
    assert data["open"] == [4]


def test_a_line_of_the_model_given_as_a_reason_is_not_the_persons(review, ask):  # noqa: F811
    review(do="edit", text=f"{OPENINGS[0]} In a poll, 90% quit.")
    review.brain.versions = lambda _: Versions(versions=["I fear that fixes fail."])
    review.brain.compared = lambda _: Compared(sentences=[1], new_words="", answer="yes")
    suggestion = ask("view", (2,), why=f"May was hard. {OPENINGS[0]}")
    data = take(review, suggestion, (0, 0))
    assert not any(OPENINGS[0].strip(".") in t for t in data["typed"])
    assert "May was hard" in " ".join(data["typed"])


def test_a_stopped_suggestion_never_comes_back(review, ask):  # noqa: F811
    from social_agent.model import ModelUnavailable

    def slow(_):
        review.agent.stop()
        review.agent.store.keep_suggestion(review.run, None)
        raise ModelUnavailable("The model took too long")

    review.brain.versions = slow
    assert ask().state == "failed"
    assert saved(review) is None
    review.brain.versions = lambda _: Versions(versions=[NEW])
    assert ask("ask", ask="More").state == "ready"  # the stop does not stay either


def test_a_published_post_has_no_open_suggestion(review, ask):  # noqa: F811
    review(do="approve")
    ask("ask", ask="More")
    review.agent.published(review.run)
    assert saved(review) is None


# In the app


def ask_web(web, id, text, **more):  # noqa: F811
    asked = {"how": "ask", "ask": "More", "sentences": [3], "text": text, "shown": text, **more}
    return web.post(f"/api/posts/{id}/suggest", json=asked)


@pytest.fixture
def ready(web, kit):  # noqa: F811
    kit.brain.versions = lambda _: Versions(versions=[NEW])
    id, _ = start(web)
    return id, reply_to(web, id, **ANSWERS)["post"]["text"]


def test_a_suggestion_over_the_web(web, ready):  # noqa: F811
    from test_app import settled

    id, text = ready
    assert ask_web(web, id, text).status_code == 200
    post = settled(web, id)
    assert (post["doing"], post["suggestion"]["state"]) == ("waiting", "ready")
    done = reply_to(
        web, id, do="accept", suggestion=post["suggestion"]["id"], picks=[[0, 0]], shown=text
    )
    assert NEW in done["post"]["text"]
    assert done["suggestion"] is None


def test_a_suggestion_can_be_left_over_the_web(web, ready):  # noqa: F811
    from test_app import settled

    id, text = ready
    ask_web(web, id, text)
    settled(web, id)
    assert web.delete(f"/api/posts/{id}/suggest?change=0").json()["suggestion"] is None


def test_the_person_can_decide_while_a_suggestion_is_written(web, kit, ready):  # noqa: F811
    from threading import Event

    from test_app import settled

    id, text = ready
    began, go = Event(), Event()

    def slow(_):
        began.set()
        go.wait(5)
        return Versions(versions=[NEW])

    kit.brain.versions = slow
    seen = ask_web(web, id, text).json()
    assert (seen["doing"], seen["suggestion"]["state"]) == ("waiting", "writing")
    assert began.wait(2)
    edited = web.post(f"/api/posts/{id}/reply", json={"do": "cite", "where": "none"}).json()
    assert edited["post"]["cite"] == "none"
    assert edited["suggestion"] is None  # nobody waits for it any more
    go.set()
    settled(web, id)
    assert web.get(f"/api/posts/{id}").json()["suggestion"] is None


def test_a_suggestion_that_was_cut_off_by_closing_is_told(web, kit, ready):  # noqa: F811
    from social_agent.suggest import Suggestion

    id, text = ready
    asked = Request(how="plainer", sentences=[3], text=text, shown=text)
    kit.store.keep_suggestion(id, Suggestion(id="x", request=asked))
    seen = web.get(f"/api/posts/{id}").json()["suggestion"]
    assert seen["state"] == "failed"
    assert "closed" in seen["problem"]


def test_a_deleted_post_leaves_no_suggestion(web, kit, ready):  # noqa: F811
    from test_app import settled

    id, text = ready
    ask_web(web, id, text)
    settled(web, id)
    assert web.delete(f"/api/posts/{id}").status_code == 200
    assert kit.store._do("SELECT * FROM suggestions") == []


def test_no_suggestion_while_the_agent_works_on_the_post(build):  # noqa: F811
    agent = build(Brain())
    run, _ = agent.start("Agents", [STUDY])
    with pytest.raises(ReplyError, match="not waiting"):
        agent.suggest(run, Request(how="plainer", text="A.", shown="A."))


def test_stopping_is_told(review, ask):  # noqa: F811
    def stop(_):
        review.agent.stop()
        review.agent._stop_now()

    review.brain.versions = stop
    assert ask().state == "failed"
