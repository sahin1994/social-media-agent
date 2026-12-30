import pytest
from helpers import source

from social_agent.check import Finding, Findings, Verdict, check_claim
from social_agent.claims import Claim, Kinds, Labeled, check, list_claims, split_draft, words_of
from social_agent.conflict import Together
from social_agent.model import ModelUnavailable
from social_agent.own_words import Compared, check_own_words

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
        if answer is Compared:
            said = self.relations.get("you") == "same"
            new = "" if said else "for a year"
            return Compared(sentences=[1], new_words=new, answer="yes" if said else "no")
        if answer is Together:
            return Together(about_b="", answer=self.relations.get("together", "no"))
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
    assert split_draft("In the U.S. 62% agree. So it is.") == [
        "In the U.S. 62% agree.",
        "So it is.",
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
        return more or ([], [])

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


def test_a_source_that_speaks_of_something_else_is_no_disagreement():
    judge = Judge(a="same", b="different", together="yes")
    done, asked = run(fact(), judge, [A, B])
    assert (done.result, asked) == (Verdict.SUPPORTED, [])
    assert [q.source_id for q in done.quotes] == ["a"]
    assert "Other runs repeated a fix too." in judge.prompts[-1]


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
    done, asked = run(fact(), Judge(new="same"), [A], more=([new], []))
    assert (done.result, asked) == (Verdict.SUPPORTED, ["Runs repeated a fix."])


def test_still_nothing_is_not_found():
    done, asked = run(fact(), Judge(), [A], more=([B], []))
    assert (done.result, len(asked)) == (Verdict.NOT_FOUND, 1)


@pytest.mark.parametrize(
    ("blocked", "more"),
    [
        (["a.com: The site refused (403)"], None),
        ([], ([], ["The limit of 10 searches was reached"])),
        ([], ([B], ["b.com: The site refused (403)"])),
    ],
)
def test_not_found_is_never_said_when_something_was_blocked(blocked, more):
    done, _ = run(fact(), Judge(), [A], blocked=blocked, more=more)
    assert done.result == Verdict.COULDNT_CHECK
    assert "refused" in done.reason or "limit" in done.reason


def test_without_any_source_it_could_not_be_checked():
    done, _ = run(fact(), Judge(), [], more=([], ["Google refused"]))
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


class Compares:
    name = "compares"

    def __init__(self, sentences, new_words="", answer="yes"):
        self.answer = Compared(sentences=sentences, new_words=new_words, answer=answer)

    def ask(self, prompt, answer):
        return self.answer if answer is Compared else Findings(findings=self.findings)

    findings = ()


@pytest.mark.parametrize(
    ("text", "answer", "verdict"),
    [
        ("I saw a fix come back.", Compares([1]), Verdict.YOUR_WORDS),
        ("I saw a fix come back.", Compares([1], "(empty)"), Verdict.YOUR_WORDS),
        ("I saw a fix come back.", Compares([1], "last week"), Verdict.YOUR_WORDS),
        ("I saw a fix come back.", Compares([1], "come back"), Verdict.DOESNT_MATCH),
        ("I saw a fix come back.", Compares([1], answer="no"), Verdict.DOESNT_MATCH),
        ("I saw a fix come back.", Compares([]), Verdict.DOESNT_MATCH),
        ("I saw a fix come back.", Compares([9]), Verdict.DOESNT_MATCH),
        # Naming the whole sentence or "I think" names nothing new
        ("I think fixes come back.", Compares([1], "I think"), Verdict.YOUR_WORDS),
        ("I saw a fix.", Compares([1], "I saw a fix."), Verdict.YOUR_WORDS),
        # Code compares the numbers, whatever the model says
        ("I saw 40 fixes come back.", Compares([1]), Verdict.DOESNT_MATCH),
    ],
)
def test_nothing_may_be_added_to_the_words_of_a_person(text, answer, verdict):
    assert check_own_words(text, YOU, answer).verdict == verdict


def test_a_no_without_any_new_words_is_asked_in_another_way():
    model = Compares([1], answer="no")
    model.findings = [Finding(sentences=[1], difference="", relation="same")]
    assert check_own_words("I saw a fix.", YOU, model).verdict == Verdict.YOUR_WORDS


@pytest.mark.parametrize(
    ("text", "said", "verdict"),
    [
        ("I am slower with tools.", [1], Verdict.DOESNT_MATCH),
        ("I am slower with tools.", [2], Verdict.YOUR_WORDS),
        ("In my view, tools make people slower.", [1], Verdict.YOUR_WORDS),
        ("I think tools make people slower.", [1], Verdict.YOUR_WORDS),
    ],
)
def test_a_general_idea_is_not_an_experience(text, said, verdict):
    words = words_of("Tools make people slower.", ["Slower with tools, every time."])
    assert check_own_words(text, words, Compares(said)).verdict == verdict


def test_an_idea_told_in_the_first_person_is_an_experience():
    words = words_of("I got slower with tools.", [])
    done = check_own_words("I am slower with tools.", words, Compares([1]))
    assert done.verdict == Verdict.YOUR_WORDS


def test_known_claims_are_kept_and_the_model_is_only_asked_about_something_new():
    first = list_claims("Runs fail. It hurts.", [], Labeler("fact", "own"))
    done = [c.model_copy(update={"result": Verdict.SUPPORTED}) for c in first]
    model = Labeler("fact", "fact", "fact")
    assert list_claims("Runs fail. It hurts.", [], model, done) == done
    assert model.prompts == []
    changed = list_claims("Runs often fail. It hurts. Runs fail.", [], model, done)
    # "It hurts" now follows another sentence, so it is checked again
    assert [c.result for c in changed] == [None, None, Verdict.SUPPORTED]


def test_advice_that_comes_from_a_source_is_supported_by_it():
    claim = Claim(text="Then consider a bigger one.", kind="own")
    done, asked = run(claim, Judge(a="same"), [A], words=YOU)
    assert (done.result, done.quotes[0].source_id, asked) == (Verdict.SUPPORTED, "a", [])


@pytest.mark.parametrize(
    "claim",
    [
        Claim(text="I tested runs for a year.", kind="own"),
        Claim(text="It took a year.", before="I tested runs.", kind="own"),
    ],
)
def test_a_source_of_others_never_shows_an_experience(claim):
    done, _ = run(claim, Judge(a="same"), [A], words=YOU)
    assert done.result == Verdict.DOESNT_MATCH


def test_a_whole_sentence_about_the_person_needs_no_model():
    words = words_of("most failures I see are repeated fixes. And more.", [])
    judge = Judge()
    text = "Most failures I see are repeated fixes."
    done, _ = run(Claim(text=text, kind="own"), judge, [A], words=words)
    assert (done.result, judge.prompts) == (Verdict.YOUR_WORDS, [])
    done, _ = run(fact(text), Judge(), [A], words=words)
    assert done.result == Verdict.NOT_FOUND  # an outside fact needs a source, whoever says it


def test_an_opinion_in_the_exact_words_of_the_person_needs_no_model():
    """Seen in the first trial of the web app. The model said "no" to the person's own sentence."""
    words = words_of(
        "Tests can be wrong", ["I start with nothing. If it scores, the test is broken."]
    )
    judge = Judge()
    text = "If it scores, the test is broken."
    done, _ = run(Claim(text=text, kind="own"), judge, words=words)
    assert (done.result, judge.prompts) == (Verdict.YOUR_WORDS, [])
