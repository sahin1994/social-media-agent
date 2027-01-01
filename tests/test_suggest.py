"""New versions of a sentence: written by the model, checked before they are used."""

import pytest
from helpers import Scripted, source

from social_agent.check import Finding, Findings, Verdict
from social_agent.claims import Claim, split_draft, with_context, words_of
from social_agent.model import ModelError, ModelUnavailable
from social_agent.own_words import Compared
from social_agent.passages import Quote
from social_agent.profile import Profile
from social_agent.suggest import (
    Changes,
    NewSentence,
    Request,
    Suggestion,
    Version,
    Versions,
    check_version,
    claims_of,
    place_of,
    ways,
    write,
)

STUDY = source(
    "We looked at agents in three companies. Errors could spread from one agent to the next. "
    "In one test 41% of the runs failed. Nobody knows how often this happens elsewhere.",
    id="s1",
)
STUDY.title = "Risks of many agents working together in large firms"
QUOTE = Quote(text="Errors could spread from one agent to the next.", source_id="s1", page=1)
SAID = Quote(text="I saw one agent copy a wrong price.", source_id="you", page=2)
TEXT = "Agents talk to each other. Errors always spread. I saw it happen.\n\nWhat now?"
KINDS = {"I saw it happen.": "own", "What now?": "other"}
RESULTS = {"Errors always spread.": (Verdict.DOESNT_MATCH, [QUOTE])}


def claims(text=TEXT, results=None):
    results = RESULTS if results is None else results
    made = []
    for before, piece in with_context(split_draft(text)):
        result, quotes = results.get(piece, (Verdict.SUPPORTED, []))
        kind = KINDS.get(piece, "fact")
        made.append(Claim(text=piece, before=before, kind=kind, result=result, quotes=quotes))
    return made


def request(how="source", sentences=(2,), text=TEXT, **more):
    return Request(how=how, sentences=list(sentences), text=text, shown=text, **more)


def ask(asked, *answers, results=None, said=(), profile=None):
    model = Scripted(*answers)
    known = claims(asked.text, results)
    changes = write(asked, known, said, [], [STUDY], profile or Profile(), model)
    return changes, model


THREE = [
    "Errors could spread.",
    "One agent's error could reach the next.",
    "Mistakes might travel.",
]


def texts(change):
    return [v.text for v in change.versions]


# Writing


def test_three_versions_of_one_sentence_with_what_the_source_says():
    [change], model = ask(request(), Versions(versions=THREE))
    assert (change.number, change.old, texts(change)) == (2, "Errors always spread.", THREE)
    assert {v.state for v in change.versions} == {"checking"}
    [prompt] = model.prompts
    assert QUOTE.text in prompt
    assert "Agents talk to each other." in prompt
    assert "I saw it happen." in prompt


@pytest.mark.parametrize(
    "bad",
    [
        "", " ", "Errors always spread.", "My guess: errors could spread.", "My take: they spread.",
        "Errors spread. https://example.com", "Errors spread. #agents",
        "Agents talk to each other. Errors could spread.", "Errors could spread. " * 30,
        '"Risks of many agents working together in large firms" says errors could spread.',
    ],
)  # fmt: skip
def test_a_version_that_is_no_use_is_left_out(bad):
    [change], _ = ask(request(), Versions(versions=[bad, THREE[0], THREE[0]]))
    assert texts(change) == [THREE[0]]


def test_without_a_useful_version_it_is_tried_once_more_and_then_it_is_an_error():
    [change], model = ask(request(), Versions(versions=[""]), Versions(versions=THREE))
    assert len(texts(change)) == 3
    assert len(model.prompts) == 2
    with pytest.raises(ModelError, match="nothing that can be used"):
        ask(request(), Versions(versions=[""]), Versions(versions=[]))


def test_the_model_is_made_to_write_three_real_texts():
    """A small model once answered with one empty text, twice."""
    form = Versions.model_json_schema()["properties"]["versions"]
    assert form["minItems"] == form["maxItems"] == 3
    assert form["items"]["minLength"] > 1


def test_long_dashes_and_missing_ends_are_cleaned():
    [change], _ = ask(request(), Versions(versions=["errors could spread \u2014 slowly"]))
    assert texts(change) == ["Errors could spread, slowly."]


def test_a_question_stays_a_question():
    [change], _ = ask(request("plainer", [4]), Versions(versions=["And now?"]))
    assert texts(change) == ["And now?"]


def test_a_view_is_written_from_the_sentence_and_the_reason_only():
    asked = request("view", why="They act faster than people can read")
    _, model = ask(
        asked, Versions(versions=["I worry that errors spread."]), said=["I am a nurse."]
    )
    assert "They act faster than people can read" in model.prompts[0]
    assert "nurse" not in model.prompts[0]


def test_what_the_person_said_is_used_for_an_experience():
    results = {"I saw it happen.": (Verdict.DOESNT_MATCH, [SAID])}
    asked = request("said", [3])
    [change], model = ask(
        asked, Versions(versions=["I saw a wrong price copied."]), results=results
    )
    assert SAID.text in model.prompts[0]
    assert change.old == "I saw it happen."


def test_only_the_chosen_words_are_to_be_changed():
    _, model = ask(request("ask", ask="Less sure", words="always"), Versions(versions=THREE))
    assert 'Change only this part of it: "always"' in model.prompts[0]


def test_the_rules_of_the_person_are_shown():
    profile = Profile(rules=["Never say synergy"])
    _, model = ask(request("shorter"), Versions(versions=["Errors spread."]), profile=profile)
    assert "Never say synergy" in model.prompts[0]


def test_the_whole_post_gives_a_change_for_each_sentence_that_is_new():
    answer = Changes(
        changes=[
            NewSentence(number=2, text="Errors spread."),
            NewSentence(number=3, text="I saw it happen."),  # not changed
            NewSentence(number=9, text="Not there."),
            NewSentence(number=4, text=""),  # take it out
            NewSentence(number=2, text="Twice."),
        ]
    )
    changes, model = ask(request("ask", [], ask="Say less"), answer)
    assert [(c.number, texts(c)) for c in changes] == [(2, ["Errors spread."]), (4, [""])]
    # Taking a sentence out is never done together with others by one click
    assert [v.state for c in changes for v in c.versions] == ["checking", "look"]
    assert "[3] I saw it happen." in model.prompts[0]


def test_of_some_chosen_sentences_no_other_is_changed():
    answer = Changes(changes=[NewSentence(number=n, text=f"New {n}.") for n in (1, 2, 3)])
    changes, _ = ask(request("plainer", [2, 3]), answer)
    assert [c.number for c in changes] == [2, 3]


LONG = "Errors in one part of the system always spread to every other part of it."


def test_to_shorten_a_post_the_long_sentences_are_named_and_only_shorter_ones_count():
    answer = Changes(
        changes=[
            NewSentence(number=1, text="Agents talk."),  # it was not asked for
            NewSentence(number=4, text=""),  # shorter does not mean gone
            NewSentence(number=2, text="Errors in one part always spread."),
            NewSentence(number=4, text=LONG[:-1] + ", and that is bad."),
        ]
    )
    text = f"Agents talk to each other. {LONG} I saw it.\n\n{LONG}"
    changes, model = ask(request("shorter", [], text), answer)
    assert "each of these sentences: 2, 4." in model.prompts[0]
    assert "An empty text" not in model.prompts[0]
    assert [(c.number, texts(c)) for c in changes] == [(2, ["Errors in one part always spread."])]


def test_the_second_try_says_what_was_wrong():
    same = Changes(changes=[NewSentence(number=2, text="Errors always spread.")])
    good = Changes(changes=[NewSentence(number=2, text="Errors spread.")])
    changes, model = ask(request("shorter", []), same, good)
    assert texts(changes[0]) == ["Errors spread."]
    assert "could not be used" not in model.prompts[0]
    assert "could not be used" in model.prompts[1]


def test_the_whole_post_can_not_be_taken_out():
    answer = Changes(changes=[NewSentence(number=n, text="") for n in (1, 2, 3, 4)])
    with pytest.raises(ModelError, match="nothing that can be used"):
        ask(request("shorter", []), answer, answer)


def test_a_model_that_is_off_is_told_at_once():
    with pytest.raises(ModelUnavailable):
        ask(request(), ModelUnavailable("Is Ollama running?"))


# Checking


def checked(text, asked=None, *answers, old=1, said=(), results=None):
    asked = asked or request()
    model = Scripted(*answers)
    known = claims(asked.text, results)
    change = write(asked, known, said, [], [STUDY], Profile(), Scripted(Versions(versions=[text])))
    words = words_of("Agents", list(said))
    [version] = change[0].versions
    return check_version(asked, known[old], old + 1, version, words, [STUDY], [], model), model


SAME = Findings(findings=[Finding(sentences=[2], difference="", relation="same")])


def test_a_version_the_source_supports_fits_and_keeps_its_quote():
    version, _ = checked("Errors could spread between agents.", None, SAME)
    assert (version.state, version.claim.result) == ("fits", Verdict.SUPPORTED)
    assert version.claim.quotes == [QUOTE]
    assert version.claim.text == version.text


def test_a_version_that_goes_further_than_the_source_says_why():
    further = Finding(sentences=[2], difference="in every firm", relation="different")
    version, _ = checked("Errors could spread in every firm.", None, Findings(findings=[further]))
    assert (version.state, version.reason) == ("look", "in every firm")


def test_a_check_without_an_answer_is_not_a_result():
    version, _ = checked("Errors could spread between agents.", None, ModelError("No answer"))
    assert (version.state, version.reason) == ("unsure", "No answer")


@pytest.mark.parametrize(
    ("text", "reason", "added"),
    [
        ("Errors can spread between agents.", "could", ""),
        ("Errors could spread in 90% of cases.", "90%", "90%"),
        ("We looked at agents in three companies. Errors could spread from one agent to the next.",
         "word for word", ""),
    ],
)  # fmt: skip
def test_code_finds_these_without_the_model(text, reason, added):
    version, model = checked(text)
    assert version.state == "look"
    assert reason in version.reason
    assert version.added == added
    assert model.prompts == []


def view(text, *answers, why="They act fast"):
    return checked(text, request("view", why=why), *answers)


def test_a_view_that_adds_nothing_is_the_persons():
    yes = Compared(sentences=[1, 2], new_words="", answer="yes")
    version, _ = view("I worry that errors spread, because agents act fast.", yes)
    claim = version.claim
    assert (version.state, claim.kind, claim.result) == ("fits", "own", Verdict.YOUR_WORDS)
    assert (claim.settled, claim.note) == ("guess", "They act fast")


def test_a_view_with_an_invented_thought_names_the_words():
    text = "I worry that errors spread, though rarely."
    no = Compared(sentences=[1], new_words="though rarely", answer="no")
    version, _ = view(text, no)
    assert (version.state, version.added) == ("look", "though rarely")


@pytest.mark.parametrize(
    ("named", "state"),
    [("", "unsure"), ("the weather", "unsure"), ("I worry that errors spread", "look")],
)
def test_a_no_to_a_view_that_names_nothing_is_a_doubt(named, state):
    text = "I worry that errors spread."
    no = Compared(sentences=[1], new_words=named, answer="no")
    version, _ = view(text, no, Findings(findings=[]))
    assert version.state == state


def test_an_old_label_is_not_shown_to_the_model():
    text = "My guess: errors spread."
    _, model = ask(request("view", [1], text), Versions(versions=["I fear errors spread."]))
    assert "My guess: errors" not in model.prompts[0]


@pytest.mark.parametrize("text", ["Errors spread fast.", "I think 41% of the runs fail."])
def test_a_view_that_reads_like_a_fact_or_gives_a_number_is_no_use(text):
    [change], _ = ask(request("view"), Versions(versions=[text, "I worry that errors spread."]))
    assert texts(change) == ["I worry that errors spread."]


def test_only_a_real_doubt_of_the_source_counts():
    quote = Quote(text="In one test 41% of the runs failed.", source_id="s1", page=1)
    results = {"Errors always spread.": (Verdict.DOESNT_MATCH, [quote])}
    same = Findings(findings=[Finding(sentences=[3], difference="", relation="same")])
    version, _ = checked("In one test 41% of runs failed.", None, same, results=results)
    assert version.state == "fits"


def test_a_version_that_leans_on_the_sentence_before_is_checked_with_it():
    version, model = checked("They could spread errors.", None, SAME)
    assert version.claim.before == "Agents talk to each other."
    assert "Agents talk to each other." in model.prompts[0]


def test_a_sentence_that_claims_nothing_needs_no_check():
    version, model = checked("And now?", request("plainer", [4]), old=3)
    assert (version.state, model.prompts) == ("fits", [])


SAYS_THE_SAME = Findings(findings=[Finding(sentences=[1], difference="", relation="same")])


def test_a_shorter_sentence_that_says_the_same_keeps_the_result():
    results = {"Errors always spread.": (Verdict.SUPPORTED, [QUOTE])}
    asked = request("shorter")
    version, model = checked("Errors spread.", asked, SAYS_THE_SAME, results=results)
    assert (version.state, version.claim.quotes) == ("fits", [QUOTE])
    [prompt] = model.prompts  # the source is not asked again
    assert "Errors always spread." in prompt
    assert STUDY.title not in prompt


def test_a_shorter_sentence_that_says_something_else_does_not_fit():
    results = {"Errors always spread.": (Verdict.SUPPORTED, [QUOTE])}
    other = Finding(sentences=[1], difference="talks about cost", relation="different")
    answers = Findings(findings=[other])
    version, _ = checked("Errors cost.", request("shorter"), answers, results=results)
    assert (version.state, version.reason) == ("look", "It says something else: talks about cost")
    nothing = Findings(findings=[])
    version, _ = checked("Errors cost.", request("shorter"), nothing, nothing, results=results)
    assert (version.state, version.reason) == ("look", "It says something else")


def test_a_shorter_open_sentence_is_also_checked_against_its_source():
    version, model = checked("Errors spread.", request("shorter"), SAYS_THE_SAME, SAME)
    assert version.state == "fits"
    assert STUDY.title in model.prompts[1]


# Which ways there are, and where a sentence stands


def test_only_ways_that_fit_are_offered_and_the_source_comes_first():
    always = ["shorter", "plainer", "ask"]
    first, wrong, own, other = claims()
    assert ways(first) == always
    assert ways(wrong) == ["source", "view", *always]
    invented = own.model_copy(update={"result": Verdict.DOESNT_MATCH, "quotes": [SAID]})
    assert ways(invented) == ["said", *always]  # what happened is not a matter of opinion
    opinion = invented.model_copy(update={"text": "I think it is risky.", "quotes": []})
    assert ways(opinion) == ["view", *always]
    assert ways(other) == always
    settled = wrong.model_copy(update={"settled": "checked"})
    assert ways(settled) == always
    pasted = wrong.model_copy(update={"settled": "source"})  # as it was done before
    assert ways(pasted) == ["source", "view", *always]


def test_a_sentence_typed_just_now_can_be_changed_too():
    text = "Agents talk to each other. I typed this. Errors always spread."
    known = claims_of(text, claims())
    assert [c.text for c in known] == split_draft(text)
    assert known[0].result == Verdict.SUPPORTED
    assert (known[1].result, known[1].kind) == (None, "own")
    assert known[2].quotes == [QUOTE]


def test_the_right_one_of_two_equal_sentences_is_found():
    twice = "Yes. It broke. No. It broke."
    [change], _ = ask(request("plainer", [4], twice), Versions(versions=["It failed."]))
    assert place_of(twice, change) == 3
    assert place_of(f"New one. Another. {twice}", change) == 5
    assert place_of("Yes. No. It broke.", change) is None  # nobody knows which one is left
    assert place_of("It broke. It broke. It broke.", change) is None
    assert place_of("Yes. No.", change) is None


def test_a_suggestion_that_was_cut_off_can_still_be_used():
    [change], _ = ask(request(), Versions(versions=THREE))
    change.versions[0] = Version(text=THREE[0], state="fits")
    cut = Suggestion(id="a", request=request(), state="checking", changes=[change]).cut_off(
        "Closed"
    )
    assert cut.state == "ready"
    assert [v.state for v in cut.changes[0].versions] == ["fits", "unsure", "unsure"]
    empty = Suggestion(id="a", request=request()).cut_off("Closed")
    assert (empty.state, empty.problem) == ("failed", "Closed")


@pytest.mark.parametrize("how", ["ask", "plainer", "shorter"])
@pytest.mark.parametrize("text", ["Bosses hide it.", "I lost a job."])
def test_a_question_that_became_a_claim_is_checked(how, text):
    asked = request(how, [4], ask="Say it" if how == "ask" else "")
    differs = Finding(sentences=[1], difference="who hides it", relation="different")
    nobody = Compared(sentences=[], new_words=text, answer="no")
    answers = [Findings(findings=[differs])] if how != "ask" else [nobody, nobody]
    version, _ = checked(text, asked, *answers, *answers, old=3)
    assert version.state != "fits"


def test_a_question_in_other_words_is_still_a_question():
    version, model = checked("What next?", request("ask", [4], ask="Say it"), old=3)
    assert (version.state, version.claim.kind) == ("fits", "other")
    assert not model.prompts


def test_a_line_that_claims_nothing_may_say_the_same_in_other_words():
    text = "Agents talk to each other. Feel free to ask me anything at all about this."
    asked = request("shorter", [2], text)
    same = Findings(findings=[Finding(sentences=[1], difference="", relation="same")])
    results = {}
    known = [c.model_copy(update={"kind": "other"}) for c in claims(text, results)]
    model = Scripted(same)
    version = Version(text="Ask me anything.")
    done = check_version(asked, known[1], 2, version, words_of("Agents", []), [STUDY], [], model)
    assert (done.state, done.claim.kind) == ("fits", "other")
