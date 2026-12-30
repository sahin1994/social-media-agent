import json

import httpx
import pytest
from pydantic import BaseModel

from social_agent.model import ModelError, ModelUnavailable, OllamaModel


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
        return httpx.Response(200, json={"message": {"content": reply}, "done_reason": "stop"})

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
