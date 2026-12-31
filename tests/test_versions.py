"""Every change of the text is a version that can be opened again."""

import json

import pytest
from test_app import kit, reply_to, start, web  # noqa: F401
from test_graph import ANSWERS, FACT, STUDY, Brain, build  # noqa: F401

from social_agent.review import Post, ReplyError, restored
from social_agent.store import NoRun


@pytest.fixture
def review(build):  # noqa: F811
    brain = Brain()
    agent = build(brain)
    run, _ = agent.start("Agents", [STUDY])
    agent.go_on(run, ANSWERS)
    brain.asked.clear()

    def do(**reply):
        return agent.go_on(run, reply).data

    do.agent, do.run, do.brain = agent, run, brain
    return do


def told(data):
    return [(v["number"], v["parent"], v["what"]) for v in data["versions"]]


def test_every_change_of_the_text_is_a_version(review):
    first = review(do="cite", where="none")
    assert told(first) == [(1, 0, "First draft")]
    assert (first["version"], first["can_undo"], first["can_redo"]) == (1, False, False)
    second = review(do="edit", text=f"{first['text']} I was there.")
    third = review(do="open_with", number=2)
    assert told(third)[1:] == [(2, 1, "You edited the text"), (3, 2, "Another opening")]
    assert (third["version"], third["can_undo"]) == (3, True)
    assert second["text"] != third["text"]


def test_undo_twice_and_redo_go_along_the_line(review):
    texts = [review(do="cite", where="none")["text"]]
    texts.append(review(do="open_with", number=2)["text"])
    texts.append(review(do="open_with", number=3)["text"])
    assert review(do="undo")["text"] == texts[1]
    back = review(do="undo")
    assert (back["text"], back["can_undo"], back["can_redo"]) == (texts[0], False, True)
    with pytest.raises(ReplyError, match="nothing to undo"):
        review(do="undo")
    assert review(do="redo")["text"] == texts[1]
    assert review(do="redo")["text"] == texts[2]
    with pytest.raises(ReplyError, match="nothing to redo"):
        review(do="redo")


def test_a_change_after_undo_loses_no_version(review):
    review(do="open_with", number=2)
    review(do="undo")
    now = review(do="open_with", number=3)
    assert [(v, p) for v, p, _ in told(now)] == [(1, 0), (2, 1), (3, 1)]
    old = review(do="restore", version=2)
    assert old["text"].startswith("Fixes come back.")
    assert old["version"] == 2
    review(do="undo")
    assert review(do="redo")["version"] == 3  # the newest change made from there


def test_a_restored_version_keeps_its_results_and_nothing_is_checked_again(review):
    first = review(do="cite", where="none")
    assert review(do="edit", text="Something else.")["typed"] == ["Something else."]
    review.brain.asked.clear()
    back = review(do="undo")
    assert back["typed"] == []
    assert [c["result"] for c in back["claims"]] == [c["result"] for c in first["claims"]]
    assert review.brain.asked == []


def test_a_claim_settled_in_a_version_is_still_settled_when_it_comes_back(review):
    wrong = FACT.replace("62", "70")
    now = review(do="edit", text=f"Fixes come back. {wrong}")
    assert now["open"] == [2]
    review(do="settle", claim=2, how="checked", note="I counted")
    review(do="undo")
    assert review(do="redo")["open"] == []


def test_a_restored_version_is_never_approved(review):
    review(do="approve")
    review(do="edit", text="Something else.")
    back = review(do="undo")
    assert not back["approved"]
    assert review.agent.store.run(review.run).state == "in review"


@pytest.mark.parametrize("version", [0, 9, "1", None, True])
def test_a_version_that_does_not_exist_is_refused(review, version):
    with pytest.raises(ReplyError):
        review(do="restore", version=version)


def test_going_back_never_makes_the_models_words_the_persons():
    now = Post(text="I tested forty repos. It broke.", version=2, allowed=["Acme"], cite="none")
    saved = Post(text="Old text.", typed=["Old text."], version=1, approved=True)
    back = restored(now, saved)
    assert (back.text, back.typed, back.version) == ("Old text.", ["Old text."], 1)
    assert "I tested forty repos." in back.written
    assert (back.approved, back.cite, back.allowed) == (False, "none", ["Acme"])


def test_a_post_from_before_the_versions_gets_its_first_one(review):
    agent, run = review.agent, review.run
    agent.store._do("DELETE FROM versions")
    config = {"configurable": {"thread_id": run}}
    old = agent._graph.get_state(config).values["post"]
    old = {k: v for k, v in old.items() if k != "version"}
    old["before"] = {**old, "text": "The text before."}
    old["claims"][1]["settled"] = "guess"
    agent._graph.update_state(config, {"post": old}, as_node="check_next")
    agent.go_on(run)
    shown = agent.look(run)["post"]
    assert told(shown) == [(1, 0, "The text so far")]
    assert not shown["can_undo"]
    now = review(do="open_with", number=2)
    assert told(now)[1:] == [(2, 1, "Another opening")]
    assert review(do="undo")["text"] == old["text"]


def test_a_deleted_post_leaves_no_version(review):
    review(do="open_with", number=2)
    review.agent.delete(review.run)
    assert review.agent.store._do("SELECT * FROM versions") == []


def test_one_version_can_be_looked_at(web):  # noqa: F811
    id, _ = start(web)
    post = reply_to(web, id, **ANSWERS)["post"]
    reply_to(web, id, do="edit", text="Something else.")
    seen = web.get(f"/api/posts/{id}/versions/1").json()
    assert seen["text"] == post["text"]
    assert [c["result"] for c in seen["claims"]] == [c["result"] for c in post["claims"]]
    assert "written" not in json.dumps(seen)
    assert web.get(f"/api/posts/{id}/versions/7").status_code == 404


def test_a_huge_number_is_no_version(review):
    with pytest.raises(ReplyError, match="no such version"):
        review(do="restore", version=10**30)
    with pytest.raises(NoRun):
        review.agent.look_at_version(review.run, 10**30)


def test_a_post_that_was_cut_by_older_rules_is_cut_again(review):
    """Before, "Dec. 10" ended a sentence, so one sentence had two claims."""
    first = review(do="edit", text="The list came out on Dec. 10 in Rome.")
    halves = [
        {**first["claims"][0], "text": t} for t in ("The list came out on Dec.", "10 in Rome.")
    ]
    config = {"configurable": {"thread_id": review.run}}
    state = review.agent._graph.get_state(config).values
    old = {**state["post"], "claims": halves}
    review.agent._graph.update_state(config, {"post": old}, as_node="check_next")
    assert review.agent.go_on(review.run).data["open"] == [1, 2]
    data = review(do="check_again")
    assert [c["text"] for c in data["claims"]] == [first["text"]]
