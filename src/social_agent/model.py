"""Ask a local model a question and get an answer in a fixed form."""

import json
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError


class ModelError(Exception):
    """The model gave no usable answer to this question."""


class ModelUnavailable(ModelError):
    """The model cannot be used at all, so asking something else will not help."""


class Model(Protocol):
    name: str

    def ask[T: BaseModel](self, prompt: str, answer: type[T]) -> T: ...


class OllamaModel:
    def __init__(
        self,
        name: str,
        url: str = "http://127.0.0.1:11434",
        client: httpx.Client | None = None,
    ):
        self.name = name
        self._url = f"{url}/api/chat"
        self._client = client or httpx.Client(timeout=httpx.Timeout(180, connect=5))

    def ask[T: BaseModel](self, prompt: str, answer: type[T]) -> T:
        # At temperature 0 a repeated question gets the same answer, so the second try differs
        for temperature in (0, 0.4):
            try:
                text = self._send(prompt, answer, temperature)
                # Some models put a sentence or a code fence around the answer
                return answer.model_validate_json(text[text.find("{") : text.rfind("}") + 1])
            except ValidationError:
                continue
        raise ModelError(f"{self.name} did not answer in the expected form")

    def _send(self, prompt: str, answer: type[BaseModel], temperature: float) -> str:
        schema = answer.model_json_schema()
        # Some models ignore "format" when thinking is off, so the form is also asked for in words
        prompt += "\n\nAnswer with JSON only, no other text. It must fit this schema:\n"
        prompt += json.dumps(schema)
        body = {
            "model": self.name,
            "messages": [{"role": "user", "content": prompt}],
            "format": schema,
            "stream": False,
            "think": False,
            # num_predict stops a model that keeps writing without end
            "options": {"temperature": temperature, "num_ctx": 16384, "num_predict": 1500},
        }
        try:
            reply = self._client.post(self._url, json=body)
        except httpx.TimeoutException as e:
            raise ModelError(f"{self.name} took too long to answer") from e
        except httpx.HTTPError as e:
            raise ModelUnavailable("The model could not be reached. Is Ollama running?") from e
        if reply.is_error:  # 404 means that the model is not installed
            kind = ModelUnavailable if reply.status_code == 404 else ModelError
            raise kind(f"Ollama answered with an error: {reply.text[:200]}")
        try:
            return reply.json()["message"]["content"]
        except (ValueError, KeyError, TypeError) as e:
            raise ModelError("Ollama gave an answer that could not be read") from e
