import json
from typing import ClassVar

import httpx
import pytest
from pydantic import BaseModel

from social_agent.claims import Kinds
from social_agent.model import ModelError, ModelUnavailable, OllamaModel
from social_agent.research import Action, SectionNotes
from social_agent.writing import Draft, Questions


class Word(BaseModel):
    word: str


def ollama(*replies):
    """A model whose server gives these replies in turn, and the requests it received."""
    sent, left = [], list(replies)

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        reply = left.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            return httpx.Response(200, content=reply)
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": "model 'tiny' not found"})
        # A real answer comes in pieces, one line for each
        pieces = [{"message": {"content": x}, "done": False} for x in (reply[:4], reply[4:])]
        lines = [*pieces, {"message": {"content": ""}, "done": True}]
        return httpx.Response(200, content="\n".join(map(json.dumps, lines)).encode())

    client = httpx.Client(transport=httpx.MockTransport(answer))
    return OllamaModel("tiny", client=client), sent


def test_sends_the_answer_format_and_returns_it_checked():
    m, sent = ollama('{"word": "yes"}')
    assert m.ask("Hello", Word) == Word(word="yes")
    assert sent[0]["model"] == "tiny"
    [message] = sent[0]["messages"]
    assert message["content"].startswith("Hello")
    # Some models ignore "format" when thinking is off, so the form is also asked for in words
    assert json.dumps(Word.model_json_schema()) in message["content"]
    assert sent[0]["format"] == Word.model_json_schema()
    assert sent[0]["options"]["temperature"] == 0
    assert sent[0]["think"] is False


def test_the_text_can_be_watched_while_it_is_written():
    m, _ = ollama('{"word": "yes"}')
    m.on_text = (seen := []).append
    m.ask("Hello", Word)
    assert seen[0] == ""  # a new answer begins
    assert seen[1] == '{"wo'
    assert seen[-1] == '{"word": "yes"}'


def test_an_answer_that_was_cut_off_is_not_used():
    m, _ = ollama(json.dumps({"message": {"content": '{"word": "yes"}'}, "done": False}).encode())
    with pytest.raises(ModelError, match="stopped in the middle"):
        m.ask("Hello", Word)


def test_an_answer_wrapped_in_other_text_is_understood():
    m, _ = ollama('Here it is:\n```json\n{"word": "yes"}\n```')
    assert m.ask("Hello", Word).word == "yes"


def test_a_broken_answer_is_tried_once_more_in_another_way():
    m, sent = ollama("not json", '{"word": "yes"}')
    assert m.ask("Hello", Word).word == "yes"
    assert sent[1]["options"] != sent[0]["options"]  # the same request would break the same way


def test_two_broken_answers_raise_a_clear_error():
    m, _ = ollama("not json", '{"other": 1}')
    with pytest.raises(ModelError, match="did not answer in the expected form"):
        m.ask("Hello", Word)


def test_a_slow_answer_raises_a_clear_error():
    m, _ = ollama(httpx.ReadTimeout("slow"))
    with pytest.raises(ModelError, match="took too long"):
        m.ask("Hello", Word)


@pytest.mark.parametrize("reply", [500, b"<html>", b"{}", b'{"message": null}'])
def test_one_failed_question_does_not_stop_the_work(reply):
    m, _ = ollama(reply, reply)
    with pytest.raises(ModelError) as e:
        m.ask("Hello", Word)
    assert not isinstance(e.value, ModelUnavailable)


def test_ollama_not_running_raises_a_clear_error():
    m, _ = ollama(httpx.ConnectError("refused"))
    with pytest.raises(ModelUnavailable, match="Is Ollama running"):
        m.ask("Hello", Word)


def test_a_model_that_is_not_installed_raises_a_clear_error():
    m, _ = ollama(404)
    with pytest.raises(ModelUnavailable, match="model 'tiny' not found"):
        m.ask("Hello", Word)


def test_reports_every_try():
    calls = []
    m, _ = ollama("not json", '{"word": "yes"}')
    m.on_call = calls.append
    m.ask("Hello", Word)
    assert [(c.answer, bool(c.error)) for c in calls] == [
        ("not json", True),
        ('{"word": "yes"}', False),
    ]
    assert calls[0].model == "tiny"
    assert calls[0].prompt.startswith("Hello")


def test_reports_a_call_that_failed():
    calls = []
    m, _ = ollama(httpx.ConnectError("refused"))
    m.on_call = calls.append
    with pytest.raises(ModelUnavailable):
        m.ask("Hello", Word)
    assert "Is Ollama running" in calls[0].error


def test_a_prompt_that_does_not_fit_is_never_sent():
    m, sent = ollama('{"word": "yes"}')
    with pytest.raises(ModelError, match="too long"):
        m.ask("word " * 10_000, Word)
    assert sent == []


def test_an_answer_to_a_cut_prompt_is_not_used():
    # Ollama drops the start of a prompt that is too long, without an error
    def answer(_):
        reply = {"message": {"content": '{"word": "yes"}'}, "prompt_eval_count": 16_384}
        reply["done"] = True
        return httpx.Response(200, json=reply)

    m = OllamaModel("tiny", client=httpx.Client(transport=httpx.MockTransport(answer)))
    with pytest.raises(ModelError, match="too long"):
        m.ask("Hello", Word)


def test_unpacks_an_answer_that_copies_the_shape_of_the_schema():
    m, sent = ollama('{"properties": {"word": "yes"}, "type": "object"}')
    assert m.ask("Hello", Word) == Word(word="yes")
    assert len(sent) == 1


class Shown(BaseModel):
    example: ClassVar[str] = '{"words": ["first", "second"]}'
    words: list[str]


def test_shows_an_example_instead_of_the_schema_if_there_is_one():
    # A small model sometimes copies a nested schema instead of filling it in
    m, sent = ollama('{"words": ["a"]}')
    m.ask("Hello", Shown)
    [message] = sent[0]["messages"]
    assert Shown.example in message["content"]
    assert "properties" not in message["content"]
    assert "properties" in sent[0]["format"]


@pytest.mark.parametrize("kind", [Action, SectionNotes, Questions, Draft, Kinds])
def test_every_example_fits_its_form(kind):
    kind.model_validate_json(kind.example)


def test_an_answer_that_goes_round_in_circles_ends_early():
    line = "We built it for three weeks. Then we threw it away, and nobody noticed a thing. "
    pieces = [{"message": {"content": x}, "done": False} for x in ['{"word": "', *[line] * 40]]
    m, sent = ollama("\n".join(map(json.dumps, pieces)).encode(), '{"word": "yes"}')
    m.on_call = (calls := []).append
    assert m.ask("Hello", Word).word == "yes"
    assert len(calls[0].answer) < 20 * len(line)
    assert "repeated itself" in calls[0].error
    assert sent[1]["options"]["temperature"] > 0


def test_lists_that_look_alike_are_no_circle():
    kinds = {"sentences": [{"number": i, "kind": "fact"} for i in range(1, 60)]}
    m, _ = ollama(json.dumps(kinds))
    assert len(m.ask("Hello", Kinds).sentences) == 59


def test_only_drafts_are_kept_from_repeating_words():
    # The claim test was made without it, and a judge has to repeat the words of a source
    m, sent = ollama('{"openings": ["A"], "body": "B"}', '{"word": "yes"}')
    m.ask("Hello", Draft)
    m.ask("Hello", Word)
    assert sent[0]["options"]["repeat_penalty"] > 1
    assert "repeat_penalty" not in sent[1]["options"]


def test_three_versions_of_a_long_sentence_are_no_circle():
    same = "the team keeps every transcript and reads the ten best runs by hand, " * 4
    versions = [f"{start}, {same}" for start in ("Today", "Since May", "Here")]
    text = json.dumps({"questions": versions})
    pieces = [{"message": {"content": text[i : i + 9]}} for i in range(0, len(text), 9)]
    lines = [*pieces, {"message": {"content": ""}, "done": True}]
    m, sent = ollama("\n".join(map(json.dumps, lines)).encode())
    assert m.ask("Hello", Questions).questions == versions
    assert len(sent) == 1
