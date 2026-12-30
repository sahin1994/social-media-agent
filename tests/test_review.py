import pytest

from social_agent.check import Verdict
from social_agent.claims import Claim, split_draft, with_context
from social_agent.passages import Quote
from social_agent.review import (
    Post,
    ReplyError,
    apply,
    changed_by_model,
    final_text,
    sources_text,
    why_not,
)

TEXT = "Fixes come back. It hurts.\n\nIn a study, 62% failed. Ask me."
QUOTE = Quote(text="62% of failed runs repeated a fix.", source_id="s1", page=3)
KINDS = {"In a study, 62% failed.": "fact", "It hurts.": "own", "Ask me.": "other"}


def post(text=TEXT, results=None, **more):
    results = results or {}
    claims = [
        Claim(text=t, before=b, kind=KINDS.get(t, "fact"), result=results.get(t, Verdict.SUPPORTED))
        for b, t in with_context(split_draft(text))
    ]
    openings = ["Fixes come back.", "Another start.", "A third one."]
    return Post(text=text, openings=openings, opening=openings[0], claims=claims, **more)


BAD = {"In a study, 62% failed.": Verdict.DOESNT_MATCH}


SOURCES = [{"title": "The study", "url": "https://example.com/study"}]


def do(p, names=(), sources=(), **reply):
    return apply(p, reply, list(names), {"s1": "The study"}, sources)


def with_quote(quote=QUOTE):
    p = post(results=BAD)
    p.claims[2].quotes = [quote]
    return p


def test_a_clear_post_can_be_approved_and_an_open_claim_stops_it():
    assert do(post(), do="approve").approved
    with pytest.raises(ReplyError, match="open: 3"):
        do(post(results=BAD), do="approve")


def test_a_claim_that_was_not_checked_yet_stops_it():
    p = post()
    p.claims[0].result = None
    assert why_not(p, [])


def test_every_change_cancels_the_approval():
    p = do(post(), do="approve")
    assert not do(p, do="edit", text="New text.").approved
    assert not do(p, do="open_with", number=2).approved


def test_an_edit_remembers_what_the_person_typed():
    done = do(post(), do="edit", text=TEXT.replace("It hurts.", "It cost me a day."))
    assert done.typed == ["It cost me a day."]


def test_another_opening():
    done = do(post(), do="open_with", number=2)
    assert done.text.startswith("Another start. It hurts.")
    assert done.opening == "Another start."
    edited = do(post(), do="edit", text="My own start. It hurts.")
    with pytest.raises(ReplyError, match="by hand"):
        do(edited, do="open_with", number=2)


def test_settle_with_the_words_of_the_source():
    done = do(with_quote(), do="settle", claim=3, how="source")
    words = 'According to "The study": "62% of failed runs repeated a fix".'
    assert words in done.text
    [new] = [c for c in done.claims if c.text == words]
    assert (new.result, new.settled, new.quotes) == (Verdict.SUPPORTED, "source", [QUOTE])


def test_settle_with_what_the_person_really_said():
    mine = Quote(text="I saw it once.", source_id="you", page=2)
    done = do(with_quote(mine), do="settle", claim=3, how="source")
    assert "I saw it once. Ask me." in done.text
    assert done.claims[-1].result == Verdict.YOUR_WORDS


def test_settle_as_a_guess_shows_it_to_the_reader():
    done = do(post(results=BAD), do="settle", claim=3, how="guess")
    assert "My guess: In a study, 62% failed. Ask me." in done.text
    assert done.claims[-1].result == Verdict.YOUR_WORDS


@pytest.mark.parametrize(
    ("claim", "left"),
    [
        (1, "It hurts.\n\nIn a study, 62% failed. Ask me."),
        (2, "Fixes come back.\n\nIn a study, 62% failed. Ask me."),
        (3, "Fixes come back. It hurts.\n\nAsk me."),
        (4, "Fixes come back. It hurts.\n\nIn a study, 62% failed."),
    ],
)
def test_settle_by_removing(claim, left):
    p = post()
    p.claims[claim - 1] = p.claims[claim - 1].model_copy(update={"kind": "fact", "result": None})
    assert do(p, do="settle", claim=claim, how="remove").text == left


def test_removing_the_only_sentence_of_a_paragraph_leaves_no_gap():
    p = post("One here.\n\nTwo here.\n\nThree here.")
    p.claims[1].result = None
    assert do(p, do="settle", claim=2, how="remove").text == "One here.\n\nThree here."


def test_the_right_one_of_two_equal_sentences_is_removed():
    p = post("It fails. One more. It fails. End.")
    p.claims[2] = p.claims[2].model_copy(update={"kind": "fact", "result": None})
    assert do(p, do="settle", claim=3, how="remove").text == "It fails. One more. End."


def test_a_fact_the_person_checked_needs_a_reason():
    with pytest.raises(ReplyError, match="reason or a link"):
        do(post(results=BAD), do="settle", claim=3, how="checked", note=" ")
    done = do(post(results=BAD), do="settle", claim=3, how="checked", note="I read the paper")
    assert (done.claims[2].settled, done.claims[2].note) == ("checked", "I read the paper")
    assert do(done, do="approve").approved


def test_the_person_can_confirm_their_own_experience_without_a_reason():
    p = post(results={"It hurts.": Verdict.DOESNT_MATCH})
    done = do(p, do="settle", claim=2, how="checked")
    assert do(done, do="approve").approved


def test_a_private_name_stops_the_approval_until_it_is_allowed():
    p, names = post("Fixes come back at Acme."), ["Acme", "Other"]
    with pytest.raises(ReplyError, match="Acme"):
        do(p, names, do="approve")
    p = do(p, names, do="allow_name", name="Acme")
    assert do(p, names, do="approve").approved


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"do": "publish"},
        {"do": "edit", "text": "  "},
        {"do": "edit"},
        {"do": "open_with", "number": 9},
        {"do": "settle", "claim": 0, "how": "remove"},
        {"do": "settle", "claim": 1, "how": "remove"},
        {"do": "settle", "claim": 3, "how": "source"},
        {"do": "settle", "claim": 3, "how": "magic"},
        {"do": "allow_name", "name": "Nobody"},
    ],
)
def test_a_reply_that_makes_no_sense_changes_nothing(reply):
    p = post(results=BAD)
    with pytest.raises(ReplyError):
        apply(p, reply, [], {})
    assert p == post(results=BAD)


def test_the_sources_stand_at_the_end_unless_the_person_wants_it_otherwise():
    p = post()
    listed = "Sources:\n- The study: https://example.com/study"
    assert final_text(p, SOURCES) == f"{TEXT}\n\n{listed}"
    assert final_text(p, []) == TEXT
    comment = do(p, do="cite", where="comment")
    assert final_text(comment, SOURCES) == TEXT
    assert sources_text(SOURCES) == listed
    with pytest.raises(ReplyError):
        do(p, do="cite", where="nowhere")


def test_another_place_for_the_sources_cancels_the_approval():
    p = do(post(), do="approve")
    assert not do(p, do="cite", where="none").approved
    assert do(p, do="cite", where="end").approved  # nothing changed


@pytest.mark.parametrize(
    "source",
    [
        {"title": "Notes of Acme", "url": "https://example.com"},
        {"title": "Notes", "url": "https://acme.com/notes"},
    ],
)
def test_a_private_name_in_a_source_stops_the_approval(source):
    p = post()
    with pytest.raises(ReplyError, match="Acme"):
        do(p, ["Acme"], [source], do="approve")
    with pytest.raises(ReplyError, match="Acme"):
        do(do(p, do="cite", where="comment"), ["Acme"], [source], do="approve")
    left_out = do(p, do="cite", where="none")
    assert do(left_out, ["Acme"], [source], do="approve").approved


def test_undo_brings_back_the_text_and_its_results():
    p = post(results=BAD)
    removed = do(p, do="settle", claim=3, how="remove")
    back = do(removed, do="undo")
    assert (back.text, back.claims, back.typed) == (p.text, p.claims, [])
    with pytest.raises(ReplyError, match="undo"):
        do(back, do="undo")


def test_undo_never_makes_the_words_of_the_model_the_persons_own():
    edited = do(post(), do="edit", text="I typed this.")
    assert edited.typed == ["I typed this."]
    assert do(edited, do="undo").typed == []


def test_undo_never_brings_back_an_approval():
    p = do(post(), do="approve")
    assert not do(do(p, do="edit", text="New."), do="undo").approved


INVENTED = "I tested it on fourty repos."


@pytest.mark.parametrize(
    ("new", "typed"),
    [
        ("I tested it on forty repos.", []),
        ("I tested it on 12 repos.", ["I tested it on 12 repos."]),
    ],
)
def test_only_a_corrected_spelling_does_not_make_a_sentence_theirs(new, typed):
    p = post(text=f"Fixes come back. {INVENTED}")
    assert do(p, do="edit", text=f"Fixes come back. {new}").typed == typed


def test_a_sentence_of_the_model_that_is_put_back_by_hand_is_not_theirs():
    p = post(written=[INVENTED])
    assert do(p, do="edit", text=f"{TEXT} {INVENTED}").typed == []
    assert do(p, do="edit", text=f"{TEXT} Another start.").typed == []
    assert do(p, do="edit", text=f"{TEXT} I was there.").typed == ["I was there."]


def test_a_request_that_repeats_a_sentence_of_the_draft_does_not_make_it_theirs():
    p = post(text=f"Fixes come back. {INVENTED}")
    ask = f'I never said "{INVENTED}" {INVENTED} It was in May.'
    typed = changed_by_model(p, ask, "Fixes come back.").typed
    assert "fourty" not in " ".join(typed)
    assert "It was in May." in " ".join(typed)


def test_what_the_model_wrote_is_remembered_after_undo():
    p = changed_by_model(post(), "Shorter", INVENTED)
    back = do(p, do="undo")
    assert do(back, do="edit", text=f"{TEXT} {INVENTED}").typed == []


def test_a_removed_sentence_is_remembered_whoever_drafted_the_post():
    p = post(text=f"Fixes come back. {INVENTED}")
    p = do(p, do="edit", text="Fixes come back. I was there.")
    p = do(p, do="edit", text=f"Fixes come back. I was there. {INVENTED}")
    assert p.typed == ["I was there."]
    p = do(p, do="edit", text="Fixes come back.")
    assert INVENTED in p.written
    assert "I was there." not in p.written
