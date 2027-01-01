import pytest
from helpers import Scripted, source

from social_agent.model import ModelError
from social_agent.passages import Quote
from social_agent.profile import OldPost, Profile
from social_agent.research import Note
from social_agent.sources import Source
from social_agent.writing import (
    PLAIN_QUESTIONS,
    Draft,
    Questions,
    _clean,
    write_draft,
    write_questions,
)

NOTES = [
    Note(
        source_id="study",
        quotes=[Quote(text="In 62% of failed runs a fix came back.", source_id="study", page=3)],
    )
]
SOURCES = [source("text", id="study")]
OPENINGS = ["First line.", "Second line.", "Third line."]
VOICE = OldPost(text="My old post", voice=True)
GOOD = Draft(openings=OPENINGS, body="In a study, 62% of failed runs repeated a fix.")


def write(*answers, said=("I saw this last week.",), profile=None):
    model = Scripted(*answers)
    done = write_draft(
        "Agents repeat fixes", list(said), NOTES, SOURCES, profile or Profile(), model
    )
    return done, model


def test_asks_two_or_three_questions_and_shows_what_was_found():
    model = Scripted(Questions(questions=["One?", " ", "Two?", "Three?", "Four?"]))
    assert write_questions("Agents repeat fixes", NOTES, SOURCES, model) == [
        "One?",
        "Two?",
        "Three?",
    ]
    assert "In 62% of failed runs a fix came back." in model.prompts[0]


def test_without_a_question_of_the_model_two_plain_ones_are_asked():
    asked = write_questions("x", [], [], Scripted(Questions(questions=[""])))
    assert asked == PLAIN_QUESTIONS


def test_the_writer_sees_the_notes_the_words_of_the_person_and_their_rules():
    profile = Profile(rules=["No emojis"], posts=[VOICE], never_mention=["Acme Corp"])
    (draft, problems), model = write(GOOD, profile=profile)
    assert (draft, problems) == (GOOD, [])
    [prompt] = model.prompts
    for text in ("62% of failed runs", "I saw this last week.", "No emojis", "My old post"):
        assert text in prompt
    assert "(example.com)" in prompt  # tells who published it
    assert "Acme" not in prompt  # the list never leaves the profile


@pytest.mark.parametrize(
    ("bad", "said", "problem"),
    [
        (GOOD.model_copy(update={"body": "word " * 300}), ["x"], "characters"),
        (GOOD.model_copy(update={"body": "I tested this myself."}), [], "I or we"),
        (GOOD.model_copy(update={"body": "We've tested this."}), [], "I or we"),
        (GOOD.model_copy(update={"body": "Read it #AI"}), ["x"], "hashtags"),
        (GOOD.model_copy(update={"body": "See https://a.com"}), ["x"], "links"),
        (GOOD.model_copy(update={"body": "Look here \U0001f447"}), ["x"], "emojis"),
        (GOOD.model_copy(update={"openings": ["Same.", "Same.", "Other."]}), ["x"], "three"),
    ],
)
def test_a_draft_that_breaks_a_rule_goes_back_once(bad, said, problem):
    (draft, problems), model = write(bad, GOOD, said=said)
    assert (draft, problems) == (GOOD, [])
    assert problem in model.prompts[1]
    assert bad.body[:20] in model.prompts[1]


def test_an_old_post_shows_only_how_the_person_sounds():
    old = "I lost two days to this \U0001f447 https://a.com/x #AI #Agents\nIt was a config file."
    _, model = write(GOOD, profile=Profile(posts=[OldPost(text=old, voice=True)]))
    assert "<post>\nI lost two days to this\nIt was a config file.\n</post>" in model.prompts[0]


def test_an_old_post_about_the_same_thing_is_not_shown():
    other = "I cooked for forty people last May. It went wrong twice, and nobody left hungry."
    posts = [OldPost(text=t, voice=True) for t in ("Agents repeat fixes all day.", other)]
    _, model = write(GOOD, profile=Profile(posts=posts))
    assert "forty people" in model.prompts[0]
    assert "all day" not in model.prompts[0]


def test_only_the_beginning_and_the_end_of_an_old_post_are_shown():
    long = "\n\n".join(["I began on a Monday.", *["Middle. " * 40] * 5, "Who else did this?"])
    _, model = write(GOOD, profile=Profile(posts=[OldPost(text=long, voice=True)]))
    shown = model.prompts[0].split("<post>")[1].split("</post>")[0]
    assert shown.strip().startswith("I began on a Monday.")
    assert shown.strip().endswith("[...]\nWho else did this?")
    assert len(shown) < 700


def test_a_sentence_of_an_old_post_goes_back_once():
    same = "Most agent failures are not failures of the model but of the tools around it."
    bad = GOOD.model_copy(update={"body": f"I saw this last week. {same}"})
    (draft, problems), model = write(bad, GOOD, profile=Profile(posts=[OldPost(text=same)]))
    assert (draft, problems) == (GOOD, [])
    assert f"already in an old post: {same}" in model.prompts[1]


def test_a_draft_that_stays_too_long_is_kept_and_the_person_is_told():
    long = GOOD.model_copy(update={"body": ("word " * 300).strip()})
    (draft, problems), _ = write(long, long)
    assert draft == long
    assert "characters" in problems[0]


def test_a_draft_with_fewer_openings_is_used_and_says_so():
    few = GOOD.model_copy(update={"openings": ["Only one."]})
    (draft, problems), _ = write(few, few)
    assert draft.openings == ["Only one."]
    assert "three different openings" in problems[0]


def test_a_draft_without_text_cannot_be_used():
    empty = GOOD.model_copy(update={"body": " "})
    with pytest.raises(ModelError):
        write(empty, empty)


def test_many_long_facts_never_make_the_question_too_long():
    long = [Quote(text="word " * 200, source_id="study", page=None)]
    model = Scripted(Questions(questions=["A?"]))
    write_questions("x", [Note(source_id="study", quotes=long)] * 60, SOURCES, model)
    assert 15_000 < len(model.prompts[0]) < 25_000


@pytest.mark.parametrize(
    "body", ["In phase I the fix came back.", "Use I/O less.", "The US uses it."]
)
def test_other_words_are_not_taken_for_the_person(body):
    (_, problems), _ = write(GOOD.model_copy(update={"body": body}), said=[])
    assert problems == []


def test_signs_that_do_not_belong_in_a_post_are_cleaned():
    messy = Draft(
        openings=[" **First** line. ", "Second\u2014line.", "Third line."],
        body="A **b**\n\n\n\nc \u2014 d",
    )
    (draft, _), _ = write(messy)
    assert draft.openings[:2] == ["First line.", "Second, line."]
    assert draft.body == "A b\n\nc, d"


def test_one_work_on_two_sites_is_shown_as_one_source():
    notes = [
        Note(source_id=i, quotes=[Quote(text=f"Fact {i}.", source_id=i, page=None)]) for i in "ab"
    ]
    sources = [
        Source(id="a", title="One Study", url="https://a.com/x", pages=[]),
        Source(id="b", title="One study ", url="https://b.org/y", pages=[]),
    ]
    model = Scripted(Questions(questions=["A?", "B?"]))
    write_questions("Agents", notes, sources, model)
    text = model.prompts[0]
    assert text.count("<source>") == 1
    assert "One Study (a.com and b.org)" in text
    assert "Fact a." in text
    assert "Fact b." in text


def test_the_text_does_not_begin_with_an_opening_again():
    twice = Draft(openings=OPENINGS, body=f"{OPENINGS[0]}\n\n{GOOD.body}")
    (draft, _), _ = write(twice)
    assert draft.body == GOOD.body
    only = Draft(openings=OPENINGS, body=OPENINGS[1])
    (draft, _), _ = write(only)
    assert draft.body == OPENINGS[1]


COPIED = "In 62% of failed runs a fix came back after the tests had been green for one day."


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (COPIED, "Copied"),
        (f'According to X, "{COPIED}"', ""),
        ("A fix came back in 62% of the runs that failed, a study says.", ""),
        ("In a study by example.com, 62% of runs failed.", "example.com"),
        ("According to example.com, 62% of runs failed.", ""),
    ],
)
def test_copied_sentences_and_a_site_taken_for_an_author_are_written_again(body, problem):
    notes = [
        Note(source_id="study", quotes=[Quote(text=COPIED, source_id="study", page=1)]),
    ]
    draft = Draft(openings=OPENINGS, body=body)
    model = Scripted(draft, draft)
    _, problems = write_draft("x", ["I saw it."], notes, SOURCES, Profile(), model)
    if problem:
        assert problem in problems[0]
        assert problems[0] in model.prompts[1]
    else:
        assert problems == []


def test_an_opening_that_the_text_says_again_is_said_once():
    draft = Draft(
        openings=[
            "I ran an agent on ten old tickets.",
            "Scores hide a lot.",
            "Ten tickets, one day.",
        ],
        body="I ran an agent on ten old tickets of ours. It closed four.\n\nThe others were hard.",
    )
    cleaned = _clean(draft)
    assert cleaned.openings[0] == "I ran an agent on ten old tickets of ours."
    assert cleaned.body == "It closed four.\n\nThe others were hard."


@pytest.mark.parametrize(
    "body",
    [
        "Scores hide a lot. And so on.",  # the same words are not all there
        "I ran an agent on ten old tickets of ours.",  # nothing would be left
        "I ran an agent on ten old tickets of ours, "
        + "and it took a long while, " * 6
        + "too. Yes.",
    ],
)
def test_a_text_that_begins_in_another_way_stays(body):
    openings = ["I ran an agent on ten old tickets.", "B", "C"]
    assert _clean(Draft(openings=openings, body=body)) == Draft(openings=openings, body=body)


def test_a_second_draft_that_puts_the_openings_into_the_text():
    bad = GOOD.model_copy(update={"body": "Look here #AI"})
    pasted = "\n\n".join([*OPENINGS, "New first line."])
    again = Draft(openings=["New first line."], body=f"{pasted}\n\nThe text.")
    (draft, problems), model = write(bad, again)
    assert draft.body == "The text."
    assert draft.openings == ["New first line.", *OPENINGS[:2]]  # filled up from the first draft
    assert problems == []
    assert '"openings"' in model.prompts[1]  # it sees what is an opening and what is text


def test_the_first_line_of_an_old_post_is_no_opening():
    profile = Profile(posts=[OldPost(text="My old line.\n\nAnd the rest.")])
    (draft, _), _ = write(
        Draft(openings=["My old line.", "Second line."], body="Text."),
        Draft(openings=["My old line.", "Third line."], body="Text."),
        profile=profile,
    )
    assert draft.openings == ["Third line.", "Second line."]


def test_a_second_draft_that_is_worse_is_not_used():
    bad = GOOD.model_copy(update={"body": "Look here #AI"})
    worse = GOOD.model_copy(update={"body": "See https://a.com #AI"})
    (draft, problems), _ = write(bad, worse)
    assert (draft.body, problems) == ("Look here #AI", ["It has hashtags"])


def test_the_model_is_told_whose_work_a_source_is():
    mine = source("text", id="mine")
    notes = [
        *NOTES,
        Note(source_id="mine", quotes=[Quote(text="It counts.", source_id="mine", page=None)]),
    ]
    model = Scripted(Questions(questions=["One?"]), GOOD)
    write_questions("Agents", notes, [*SOURCES, mine], model, own={"mine"})
    write_draft("Agents", ["I saw it."], notes, [*SOURCES, mine], Profile(), model, own={"mine"})
    for prompt in model.prompts:
        theirs, own = prompt.split("<source>")[1:3]
        assert "Made by: other people" in theirs
        assert "Made by: the person" in own


def test_a_question_about_something_the_person_never_said_is_dropped():
    asked = ["You mentioned a tool, why did you build it?", "As you said, was it hard?", "One?"]
    model = Scripted(Questions(questions=asked), Questions(questions=asked[:2]))
    assert write_questions("Agents", NOTES, SOURCES, model) == ["One?"]
    assert write_questions("Agents", NOTES, SOURCES, model) == PLAIN_QUESTIONS


def test_a_draft_gets_only_as_many_facts_as_fit_a_post():
    long = [Quote(text=f"Fact {i} " + "x" * 300, source_id="study", page=None) for i in range(40)]
    model = Scripted(GOOD)
    notes = [Note(source_id="study", quotes=[q]) for q in long]
    write_draft("Agents", ["I saw it."], notes, SOURCES, Profile(), model)
    assert "Fact 0 " in model.prompts[0]
    assert model.prompts[0].count("Fact ") < 10
