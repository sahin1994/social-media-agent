import re

from helpers import source

from social_agent.passages import find_passages, split_source

LONG = source(
    " ".join(f"Sentence number {i} is about tests and agents." for i in range(120)),
    "word " * 700,  # no sentence ends at all
)
STUDY = split_source(
    source(
        "We follow 1,214 agent runs across four code repositories.",
        "Agents were given a list of failed runs, and many runs failed again and again.",
        "Among failed runs, 62% contained at least one repeated repair.",
        "The weather was good.",
    )
)


def words(texts):
    return set(re.findall(r"\w+", " ".join(texts)))


def test_passages_never_cross_a_page_and_keep_every_word():
    parts = split_source(LONG)
    assert max(len(p.text) for p in parts) <= 1000
    assert words(p.text for p in parts) == words(p.text for p in LONG.pages)
    assert {p.page for p in parts} == {1, 2}


def test_neighbors_share_a_sentence():
    first, second = split_source(LONG)[:2]
    assert second.text.split(". ")[0] in first.text


def test_pdf_line_breaks_do_not_end_a_sentence():
    [p] = split_source(source("The same repair was\r\nrepeated often."))
    assert p.text == "The same repair was repeated often."


def test_hard_wrapped_lines_are_joined():
    # A half sentence can say the opposite of the whole one
    text = "In our tests the agents do not\nrepeat repairs often. Runs:\n- one\n- two\n\nThe end"
    [p] = split_source(source(text, paged=False))
    assert p.sentences == [
        "In our tests the agents do not repeat repairs often.",
        "Runs:",
        "- one",
        "- two",
        "The end",
    ]


def test_long_lines_are_joined_before_a_name_too():
    first = "This PEP proposes a build option that removes the lock from the reference"
    [p] = split_source(source(f"{first}\nPython interpreter. Good.\nNext", paged=False))
    assert p.sentences == [f"{first} Python interpreter.", "Good.", "Next"]


def test_full_uses_the_whole_page_text():
    s = source("Clean text.", full_text="Released on January 26, 2023", paged=False)
    assert [p.text for p in split_source(s, full=True)] == ["Released on January 26, 2023"]


def test_the_passage_with_the_number_comes_first():
    assert find_passages("62% of failed runs repeated a fix", STUDY)[0].page == 3


def test_a_wrong_number_still_finds_the_right_passage():
    assert find_passages("The study followed 1,500 agent runs", STUDY)[0].page == 1


def test_word_forms_are_matched():
    assert find_passages("The agent repeats repairs", STUDY)[0].page == 3


def test_nothing_in_common_finds_nothing():
    assert find_passages("Quantum llamas", STUDY) == []


def test_search_words_with_symbols_do_not_break_the_search():
    assert find_passages('C++ "failed" AND (NOT) 50%* NEAR', STUDY)
    assert find_passages("?!", STUDY) == []


def test_full_leaves_out_what_the_clean_text_already_has():
    # Reading the article a second time would only cost time
    s = source(
        "The study followed 1,214 runs. It was dull.",
        full_text="Menu The study  followed 1,214 runs. It was dull. Released on January 26, 2023.",
        paged=False,
    )
    assert [p.text for p in split_source(s, full=True)] == ["Released on January 26, 2023."]
