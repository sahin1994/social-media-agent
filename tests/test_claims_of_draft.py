import pytest
from helpers import source

from social_agent.check import Finding, Findings, Verdict, check_claim
from social_agent.claims import Claim, Kinds, Labeled, check, list_claims, split_draft
from social_agent.model import ModelUnavailable
from social_agent.web import SourceBlocked

DRAFT = """Agents repeat fixes.

I saw this last week. In a study, 62% of failed runs repeated a fix. It took hours.

What do you think?"""


class Labeler:
    """Gives each sentence the kind it was told, or none."""

    name = "labeler"

    def __init__(self, *kinds):
        self.kinds, self.prompts = kinds, []

    def ask(self, prompt, answer):
        self.prompts.append(prompt)
        return Kinds(
            sentences=[Labeled(number=i, kind=k) for i, k in enumerate(self.kinds, 1) if k]
        )


class Judge:
    """Knows for each source what it says about a claim: same, different or nothing."""

    name = "judge"

    def __init__(self, **relations):
        self.relations, self.prompts = relations, []

    def ask(self, prompt, answer):
        self.prompts.append(prompt)
        found, number = [], 0
        for box in prompt.split("Sources:\n<source>")[-1].split("<source>"):
            title = box.split("Title: ")[1].split("\n")[0]
            count = box.count("\n[")
            if relation := self.relations.get(title):
                found.append(Finding(sentences=[number + 1], difference="", relation=relation))
            number += count
        return Findings(findings=found)


def fact(text="Runs repeated a fix.", **more):
    return Claim(text=text, kind="fact", **more)


def test_every_piece_is_an_exact_part_of_the_draft():
    pieces = split_draft(DRAFT)
    assert pieces == [
        "Agents repeat fixes.",
        "I saw this last week.",
        "In a study, 62% of failed runs repeated a fix.",
        "It took hours.",
        "What do you think?",
    ]
    assert split_draft("no end sign\nnext line, vs. 45% and 3.5 more") == [
        "no end sign",
        "next line, vs. 45% and 3.5 more",
    ]


def test_the_model_sorts_the_sentences():
    model = Labeler("fact", "own", "fact", "own", "other")
    claims = list_claims(DRAFT, ["I saw it"], model)
    assert [c.kind for c in claims] == ["fact", "own", "fact", "own", "other"]
    assert "I saw it" in model.prompts[0]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("It fell by 40%.", "fact"),
        ("Then we have Postgres.", "fact"),
        ("This way is faster.", "fact"),
        ("Tools are better than people.", "fact"),
        ("Here is the thing.", "other"),
        ("Have you tried Postgres?", "other"),
        ("Did you know that 40% fail?", "fact"),
        ("AI is everywhere.", "other"),
    ],
)
def test_code_finds_facts_the_model_left_out(text, kind):
    [claim] = list_claims(text, [], Labeler(None))
    assert claim.kind == kind


def test_a_fact_cannot_hide_as_an_opinion():
    draft = "I like tests. Postgres is twice as fast. Nobody knows why. Postgres is twice as fast."
    claims = list_claims(draft, [], Labeler("own", "own", "own", "own"))
    assert [c.kind for c in claims] == ["own", "own", "own", "fact"]


def test_a_sentence_that_leans_on_the_one_before_carries_it():
    draft = "Copilot was tested. It saved time. This held for a year. Tests passed."
    claims = list_claims(draft, [], Labeler("fact", "fact", "fact", "fact"))
    assert [c.before for c in claims] == [
        "",
        "Copilot was tested.",
        "Copilot was tested. It saved time.",
        "",
    ]


def test_the_model_sees_what_it_means_but_only_when_needed():
    judge = Judge(study="same")
    check_claim("It saved time.", [source("Copilot saved time.")], judge, context="Copilot.")
    check_claim("Copilot saved time.", [source("Copilot saved time.")], judge)
    assert "Copilot.\n" in judge.prompts[0]
    assert judge.prompts[1].endswith("</source>\n\nClaim: Copilot saved time.")


def run(claim, judge, sources=(), words=None, own=(), blocked=(), more=None):
    asked = []

    def find_more(text):
        asked.append(text)
        if isinstance(more, Exception):
            raise more
        return more or []

    done = check(claim, words, list(sources), list(own), list(blocked), judge, find_more)
    return done, asked


YOU = source("I saw runs repeat a fix last week.", id="you")
A = source("Runs repeated a fix in one study.", id="a")
B = source("Other runs repeated a fix too.", id="b")


def test_what_the_person_said_is_their_words():
    done, asked = run(Claim(text="I saw it.", kind="own"), Judge(you="same"), words=YOU)
    assert (done.result, asked) == (Verdict.YOUR_WORDS, [])


@pytest.mark.parametrize("relation", ["different", None])
def test_an_invented_experience_is_caught(relation):
    claim = Claim(text="I tested runs for a year.", kind="own")
    done, asked = run(claim, Judge(you=relation, a="same"), [A], words=YOU)
    assert done.result == Verdict.DOESNT_MATCH
    assert "You didn't say this" in done.reason
    assert asked == []


def test_an_experience_is_invented_if_the_person_said_nothing():
    done, _ = run(Claim(text="I tested runs.", kind="own"), Judge())
    assert done.result == Verdict.DOESNT_MATCH


def test_the_own_repo_can_show_an_experience():
    repo = source("Runs a fix in twelve lines.", id="repo")
    claim = Claim(text="I wrote a fix that runs.", kind="own")
    done, _ = run(claim, Judge(repo="same"), words=YOU, own=[repo])
    assert done.result == Verdict.YOUR_WORDS
    assert done.quotes[0].source_id == "repo"


def test_one_source_is_enough_when_no_other_disagrees():
    done, asked = run(fact(), Judge(a="same"), [A, B])
    assert (done.result, asked) == (Verdict.SUPPORTED, [])
    assert [q.source_id for q in done.quotes] == ["a"]


def test_a_disagreement_wins_and_shows_both_quotes():
    done, _ = run(fact(), Judge(a="same", b="different"), [A, B])
    assert done.result == Verdict.DOESNT_MATCH
    assert {q.source_id for q in done.quotes} == {"a", "b"}
    assert "Another source supports it" in done.reason


def test_the_best_source_is_asked_alone_first():
    judge = Judge(b="same")
    best = source("Runs repeated a fix 62% of the time.", id="b")
    run(fact("Runs repeated a fix 62% of the time."), judge, [A, best])
    assert "Title: b" in judge.prompts[0]
    assert "Title: a" not in judge.prompts[0]


def test_a_claim_without_a_match_gets_one_new_search():
    new = source("Runs repeated a fix, we found.", id="new")
    done, asked = run(fact(), Judge(new="same"), [A], more=[new])
    assert (done.result, asked) == (Verdict.SUPPORTED, ["Runs repeated a fix."])


def test_still_nothing_is_not_found():
    done, asked = run(fact(), Judge(), [A], more=[B])
    assert (done.result, len(asked)) == (Verdict.NOT_FOUND, 1)


@pytest.mark.parametrize(
    ("blocked", "more"),
    [
        (["a.com: The site refused (403)"], []),
        ([], SourceBlocked("The limit of 10 searches was reached")),
    ],
)
def test_not_found_is_never_said_when_something_was_blocked(blocked, more):
    done, _ = run(fact(), Judge(), [A], blocked=blocked, more=more)
    assert done.result == Verdict.COULDNT_CHECK
    assert "refused" in done.reason or "limit" in done.reason


def test_without_any_source_it_could_not_be_checked():
    done, _ = run(fact(), Judge(), [], more=SourceBlocked("Google refused"))
    assert done.result == Verdict.COULDNT_CHECK


def test_other_sentences_need_no_check():
    claim = Claim(text="What do you think?", kind="other")
    done, asked = run(claim, Judge(), [A])
    assert (done.result, done.open, asked) == (None, False, [])


def test_only_a_clear_or_settled_claim_is_closed():
    assert fact(result=Verdict.NOT_FOUND).open
    assert fact(result=None).open
    assert not fact(result=Verdict.SUPPORTED).open
    assert not fact(result=Verdict.YOUR_WORDS).open
    assert not fact(result=Verdict.NOT_FOUND, settled="checked", note="My own test").open


def test_a_missing_model_stops_the_work():
    class Gone:
        name = "gone"

        def ask(self, *_):
            raise ModelUnavailable("Is Ollama running?")

    with pytest.raises(ModelUnavailable):
        run(fact(), Gone(), [A])
