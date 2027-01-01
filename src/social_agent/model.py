"""Ask a local model a question and get an answer in a fixed form."""

import json
import time
from collections.abc import Callable, Iterable
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

WINDOW = 16_384  # tokens a model can see at once, with its answer
MAX_ANSWER = 1_500  # stops a model that keeps writing without end
CIRCLE = 200  # characters. When the same ones come too often, the answer is ended
MAX_SAME = 4  # times. Three versions of one long sentence are fine
MAX_PROMPT = 40_000  # characters. Text full of numbers takes one token for about 2.7 of them


class ModelError(Exception):
    """The model gave no usable answer to this question."""


class ModelUnavailable(ModelError):
    """The model cannot be used at all, so asking something else will not help."""


class _Circle(Exception):
    """A small model can write the same lines again and again until its answer is full."""


class ModelCall(BaseModel):
    model: str
    prompt: str
    answer: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0
    error: str = ""


class Model(Protocol):
    name: str

    def ask[T: BaseModel](self, prompt: str, answer: type[T]) -> T: ...


class OllamaModel:
    def __init__(
        self,
        name: str,
        url: str = "http://127.0.0.1:11434",
        client: httpx.Client | None = None,
        on_call: Callable[[ModelCall], None] | None = None,
        on_text: Callable[[str], None] | None = None,
    ):
        """`on_text` hears the answer so far. If it raises an error, the answer ends there."""
        self.name, self.on_call, self.on_text = name, on_call, on_text
        self._url = f"{url}/api/chat"
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(180, connect=5),
            trust_env=False,  # a proxy would see every question
        )

    def problem(self) -> str:
        """What stands in the way of using the model. Empty if it is ready."""
        try:
            reply = self._client.get(self._url.replace("/api/chat", "/api/tags"), timeout=3)
            names = {m["name"] for m in reply.json()["models"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return "Ollama is not running"
        wanted = self.name if ":" in self.name else f"{self.name}:latest"
        return "" if wanted in names else "The model is not installed"

    def ask[T: BaseModel](self, prompt: str, answer: type[T]) -> T:
        schema = answer.model_json_schema()
        # Some models ignore "format" when thinking is off, so the form is also asked for in words
        if example := getattr(answer, "example", ""):
            prompt += f"\n\nAnswer with JSON only, no other text, in this form:\n{example}"
        else:
            prompt += "\n\nAnswer with JSON only, no other text. It must fit this schema:\n"
            prompt += json.dumps(schema)
        if len(prompt) > MAX_PROMPT:
            raise ModelError(f"The question was too long for {self.name}")
        # At temperature 0 a repeated question gets the same answer, so the second try differs
        for temperature in (0, 0.4):
            call = ModelCall(model=self.name, prompt=prompt)
            started = time.monotonic()
            try:
                self._send(
                    call, schema, {**getattr(answer, "options", {}), "temperature": temperature}
                )
                return _read(call.answer, answer)
            except ValidationError:
                call.error = "The answer did not have the expected form"
            except _Circle:
                call.error = "The answer repeated itself"
            except ModelError as e:
                call.error = str(e)
                raise
            finally:
                call.seconds = round(time.monotonic() - started, 1)
                if self.on_call:
                    self.on_call(call)
        raise ModelError(f"{self.name} did not answer in the expected form")

    def _send(self, call: ModelCall, schema: dict, options: dict) -> None:
        """Fills in the answer."""
        body = {
            "model": self.name,
            "messages": [{"role": "user", "content": call.prompt}],
            "format": schema,
            "stream": True,
            "think": False,
            "options": {"num_ctx": WINDOW, "num_predict": MAX_ANSWER, **options},
        }
        try:
            with self._client.stream("POST", self._url, json=body) as reply:
                if reply.is_error:  # 404 means that the model is not installed
                    kind = ModelUnavailable if reply.status_code == 404 else ModelError
                    text = reply.read().decode(errors="replace")[:200]
                    raise kind(f"Ollama answered with an error: {text}")
                self._receive(call, reply.iter_lines())
        except httpx.TimeoutException as e:
            raise ModelError(f"{self.name} took too long to answer") from e
        except httpx.HTTPError as e:
            raise ModelUnavailable("The model could not be reached. Is Ollama running?") from e
        if call.tokens_in > WINDOW - MAX_ANSWER:  # Ollama cuts a long prompt without an error
            raise ModelError(f"The question was too long for {self.name}")

    def _receive(self, call: ModelCall, lines: Iterable[str]) -> None:
        self._show(call)
        data: dict = {}
        for line in filter(None, lines):
            try:
                data = json.loads(line)
                call.answer += data["message"]["content"]
                call.tokens_in = data.get("prompt_eval_count") or 0
                call.tokens_out = data.get("eval_count") or 0
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise ModelError("Ollama gave an answer that could not be read") from e
            self._show(call)
            end = call.answer[-CIRCLE:]
            if len(end) == CIRCLE and call.answer.count(end) > MAX_SAME:
                raise _Circle
        if not data.get("done"):
            raise ModelError("The answer stopped in the middle")

    def _show(self, call: ModelCall) -> None:
        if self.on_text:
            self.on_text(call.answer)


def _read[T: BaseModel](text: str, answer: type[T]) -> T:
    # Some models put a sentence or a code fence around the answer
    text = text[text.find("{") : text.rfind("}") + 1]
    try:
        return answer.model_validate_json(text)
    except ValidationError:
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        # Others copy the shape of the schema and put the answer in its "properties"
        if isinstance(data, dict) and isinstance(inner := data.get("properties"), dict):
            return answer.model_validate(inner)
        raise
