"""Record what every step got, what it gave, and what it sent out of the computer."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal

from social_agent.model import ModelCall
from social_agent.store import SavedStep, Store

Kind = Literal["AI model", "search and reading", "plain code", "waiting for you"]


class Step:
    def __init__(self) -> None:
        self.output: Any = None
        self.calls: list[ModelCall] = []
        self.sent_out: list[dict[str, str]] = []
        self.before_sending: Callable[[], None] = lambda: None  # an error here stops it

    def sent(self, site: str, words: str) -> None:
        """Called right before the words leave the computer."""
        self.before_sending()
        self.sent_out.append({"site": site, "words": words})


class Recorder:
    def __init__(
        self, store: Store, run_id: str, on_step: Callable[[SavedStep], None] | None = None
    ):
        self._store, self._run_id, self._on_step = store, run_id, on_step
        self._open: Step | None = None

    @contextmanager
    def step(self, name: str, kind: Kind, why: str = "", input: Any = None) -> Iterator[Step]:
        """Saved when it starts, so a step that was cut off can still be seen."""
        number = self._store.start_step(self._run_id, name, kind, why, input)
        step, error = Step(), ""
        self._open = step
        try:
            yield step
        except BaseException as e:
            error = str(e) or type(e).__name__
            raise
        finally:
            self._open = None
            saved = self._store.end_step(
                self._run_id, number, step.output, step.calls, step.sent_out, error
            )
            if self._on_step:
                self._on_step(saved)

    def add_call(self, call: ModelCall) -> None:
        if self._open is None:
            raise RuntimeError("A model was asked outside a recorded step")
        self._open.calls.append(call)


def about(step: SavedStep, length: int = 0) -> str:
    """One line about what came out."""
    output = step.output if isinstance(step.output, dict) else {}
    match step.name:
        case "Decide what to do":
            text = f"{output.get('tool', '')} {output.get('query', '')} {output.get('problem', '')}"
        case "Search the web":
            text = output.get("blocked") or f"{len(output.get('results', []))} results"
        case "Take notes":
            text = f"{len(output.get('notes', []))} notes from {step.input}"
        case "Check a claim":
            text = f"{output.get('result', '')}: {step.input}"
        case _:
            text = ""
    text = " ".join(str(text).split())
    return text if not length or len(text) <= length else f"{text[: length - 1]}…"
