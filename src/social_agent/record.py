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


_WAYS = {
    "source": "Match the source",
    "said": "Use what you said",
    "view": "Make it your view",
    "shorter": "Shorter",
    "plainer": "Plainer words",
    "ask": "You asked:",
}
STATES = {"fits": "Fits", "look": "Look at it", "unsure": "Couldn't check"}


def about(step: SavedStep, length: int = 0) -> str:
    """One line about what came out."""
    output = step.output if isinstance(step.output, dict) else {}
    match step.name:
        case _ if step.ended is None:
            text = ""  # there is nothing to tell yet
        case "Decide what to do":
            numbers = ", ".join(map(str, output.get("results", [])))
            text = {
                "search_web": f"Search for: {output.get('query')}",
                "read_pages": f"Read results {numbers}",
                "finish": "Enough is known",
            }.get(output.get("tool", ""), "")
            text = f"{text}. {output['problem']}" if output.get("problem") else text
        case "Search the web":
            text = output.get("blocked") or _count(output.get("results", []), "result")
        case "Open pages":
            text = f"{_count(output.get('read', []), 'page')} read"
            if output.get("blocked"):
                text += f", {len(output['blocked'])} not possible"
        case "Take notes":
            text = f"{_count(output.get('notes', []), 'note')} from {step.input}"
        case "Your decision":
            text = _decision(step.input if isinstance(step.input, dict) else {})
        case "Change the draft":  # posts from before there were suggestions
            text = f"You asked: {step.input}"
        case "Suggest a change":
            asked = step.input if isinstance(step.input, dict) else {}
            text = f"{_WAYS.get(asked.get('how', ''), '')} {asked.get('ask', '')}"
        case "Check a suggestion":
            text = f"{STATES.get(output.get('state', ''), '')}: {step.input}"
        case "Check a claim":
            text = f"{output.get('result', '')}: {step.input}"
        case "Read a place":
            where = step.input.get("where") if isinstance(step.input, dict) else ""
            text = output.get("problem") or f"{len(output.get('found', []))} new"
            text = f"{where}: {text}"
        case "Compare with your topics":
            text = f"{len(output.get('kept', []))} of {output.get('new', 0)} fit"
        case "Choose topics":
            text = _count(step.output if isinstance(step.output, list) else [], "topic")
        case _:
            text = ""
    text = " ".join(str(text).split())
    return text if not length or len(text) <= length else f"{text[: length - 1]}…"


def _decision(reply: dict[str, Any]) -> str:
    match reply.get("do"):
        case "settle":
            return f"Settled claim {reply.get('claim')}: {reply.get('how')}"
        case "open_with":
            return f"Chose opening {reply.get('number')}"
        case "allow_name":
            return f"Allowed the name {reply.get('name')}"
        case "accept":
            return f"Took {_count(reply.get('picks', []), 'suggestion')}"
        case "restore":
            return f"Went back to version {reply.get('version')}"
        case "cite":
            return f"Sources: {reply.get('where')}"
        case "change":
            return f"Asked for a change: {reply.get('ask')}"
        case do:
            told = {
                "approve": "Approved the text",
                "edit": "Edited the text",
                "undo": "Took the last change back",
                "redo": "Made the change again",
                "check_again": "Asked to check again",
            }
            return told.get(str(do), "")


def _count(things: list[Any], name: str) -> str:
    return f"{len(things)} {name}{'' if len(things) == 1 else 's'}"
