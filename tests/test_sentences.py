import json
from pathlib import Path

import pytest

from social_agent.claims import split_draft, with_context
from social_agent.passages import split_source
from social_agent.sources import Page, Source

CASES = json.loads((Path(__file__).parent / "shared" / "sentences.json").read_text())


@pytest.mark.parametrize(("text", "sentences"), CASES)
def test_a_draft_is_cut_like_on_the_screen(text, sentences):
    assert split_draft(text) == sentences


def test_a_date_in_a_source_stays_in_one_sentence():
    text = "WILMINGTON, Del. Dec. 10, 2025. The project released the list. It has ten risks."
    source = Source(id="s", title="T", url="", pages=[Page(number=None, text=text)])
    [passage] = split_source(source)
    assert any("Dec. 10, 2025." in s for s in passage.sentences)
    assert "The project released the list." in passage.sentences


LEANS = json.loads((Path(__file__).parent / "shared" / "leans.json").read_text())


@pytest.mark.parametrize(("text", "leans"), LEANS)
def test_what_leans_on_the_sentence_before_is_the_same_on_the_screen(text, leans):
    assert bool(with_context(["We left.", text])[1][0]) == leans


def test_a_source_is_cut_as_in_the_claim_test():
    text = "We follow Lee et al. The scores in Fig. 3 went up. J. Smith agrees with that."
    source = Source(id="s", title="T", url="", pages=[Page(number=None, text=text)])
    [passage] = split_source(source)
    assert passage.sentences[0] == "We follow Lee et al."
