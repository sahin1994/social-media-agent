"""List what a draft claims, and check every claim against the sources or the person's words."""

import re
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel

from social_agent.check import Check, Verdict, check_claim
from social_agent.model import Model
from social_agent.numbers import find_numbers
from social_agent.passages import NO_TAGS, SENTENCE_END, Quote, find_passages, split_source
from social_agent.sources import Source
from social_agent.web import SourceBlocked
from social_agent.writing import speaks_of_self

Kind = Literal["fact", "own", "other"]
FindMore = Callable[[str], list[Source]]

_NAME = re.compile(r"(?<=[\w,;)] )(?!(?:I|AI|LLMs?|LinkedIn)\b)[A-Z][\w-]*")
_COMPARISON = re.compile(
    r"\bthan\b|\b(?:fast|slow|cheap|larg|small|high|low|strong|weak|bett|worse|best|worst)"
    r"(?:er|est)?\b|\b(?:most|least|twice|half|double[ds]?|triple[ds]?)\b",
    re.IGNORECASE,
)
_SHORT_FORM = re.compile(r"\b(?:vs|e\.g|i\.e|al|Fig|No|Dr|Mr|Mrs|Ms|approx|[A-Z])\.$")
# Words that only make sense with the sentence before
_LEANS = re.compile(
    r"\b(?:it|its|this|that|these|those|they|them|their|he|him|his|she|her|both|same)\b"
    r"|^(?:But|And|So|Yet|Still|Then|Also|Instead|However)\b",
    re.IGNORECASE,
)

_SORT = """\
Below is a post, one numbered sentence per line. Give every sentence one kind:

- own: what the writer did, saw, felt, wants or thinks, and advice they give.
- fact: something about the world that is true or false and that a reader could look up: a \
result, a number, what a study found, what a product does. If a sentence holds both, choose fact.
- other: a question, a greeting, or a line that says nothing that could be false.

What the writer said about themselves:
{said}

The post:
{sentences}"""


class Labeled(BaseModel):
    number: int
    kind: Kind


class Kinds(BaseModel):
    sentences: list[Labeled]


class Claim(BaseModel):
    """One sentence of the draft. `before` is the text it leans on, if it does."""

    text: str
    before: str = ""
    kind: Kind
    result: Verdict | None = None
    reason: str = ""
    quotes: list[Quote] = []
    settled: Literal["", "source", "guess", "checked"] = ""
    note: str = ""  # what the person gave as proof

    @property
    def key(self) -> tuple[str, str]:
        return self.before, self.text

    @property
    def open(self) -> bool:
        """The person still has to do something about it."""
        clear = self.result in (Verdict.SUPPORTED, Verdict.YOUR_WORDS)
        return self.kind != "other" and not clear and not self.settled


def split_draft(text: str) -> list[str]:
    """The sentences, each an exact piece of the text."""
    pieces = []
    for line in filter(None, map(str.strip, text.splitlines())):
        start = 0
        for end in SENTENCE_END.finditer(line):
            if not _SHORT_FORM.search(line, start, end.start()):
                pieces.append(line[start : end.start()])
                start = end.end()
        pieces.append(line[start:])
    return pieces


def list_claims(text: str, said: Sequence[str], model: Model) -> list[Claim]:
    pieces = split_draft(text)
    if not pieces:
        return []
    numbered = "\n".join(f"[{i}] {p}" for i, p in enumerate(pieces, 1))
    prompt = _SORT.format(
        said="\n".join(f"- {s}" for s in said) or "- nothing", sentences=numbered
    ).translate(NO_TAGS)
    kinds = {s.number: s.kind for s in model.ask(prompt, Kinds).sentences}

    claims: list[Claim] = []
    for i, piece in enumerate(pieces):
        last = claims[-1] if claims else None
        before = f"{last.before} {last.text}".strip() if last and _LEANS.search(piece) else ""
        nearby = " ".join(pieces[max(0, i - 1) : i + 1])
        kind = _sure_kind(piece, kinds.get(i + 1, "other"), speaks_of_self(nearby))
        claims.append(Claim(text=piece, before=before, kind=kind))
    return claims


def _sure_kind(piece: str, kind: Kind, of_self: bool) -> Kind:
    """What a sentence with a number, a name or a comparison says is never taken on trust."""
    checkable = bool(find_numbers(piece)) or (
        not piece.endswith("?") and bool(_NAME.search(piece) or _COMPARISON.search(piece))
    )
    if checkable and (kind == "other" or (kind == "own" and not of_self)):
        return "fact"
    return kind


def check(
    claim: Claim,
    words: Source | None,
    sources: Sequence[Source],
    own_sources: Sequence[Source],
    blocked: Sequence[str],
    model: Model,
    find_more: FindMore,
) -> Claim:
    """`words` holds what the person said. `find_more` runs one new search for a claim."""
    if claim.kind == "other":
        return claim

    def ask(among: Sequence[Source]) -> Check:
        return check_claim(claim.text, list(among), model, context=claim.before)

    if claim.kind == "own":
        found = _own(ask, words, own_sources)
    else:
        found = _fact(claim.text, ask, sources, blocked, find_more)
    return claim.model_copy(
        update={"result": found.verdict, "reason": found.reason, "quotes": found.quotes}
    )


def _own(
    ask: Callable[[Sequence[Source]], Check], words: Source | None, own_sources: Sequence[Source]
) -> Check:
    checks = [ask(among) for among in ([words] if words else [], own_sources) if among]
    for found in checks:
        if found.verdict == Verdict.SUPPORTED:
            return found.model_copy(update={"verdict": Verdict.YOUR_WORDS, "reason": "You said it"})
    for found in checks:
        if found.verdict == Verdict.COULDNT_CHECK:
            return found
    why = next((c.reason for c in checks if c.verdict == Verdict.DOESNT_MATCH), "")
    return Check(
        claim="",
        verdict=Verdict.DOESNT_MATCH,
        reason=f"You didn't say this{f': {why}' if why else ''}",
        quotes=[q for c in checks for q in c.quotes],
    )


def _fact(
    text: str,
    ask: Callable[[Sequence[Source]], Check],
    sources: Sequence[Source],
    blocked: Sequence[str],
    find_more: FindMore,
) -> Check:
    checks = []
    if sources:
        best = _best_source(text, sources)
        checks.append(ask([best]))
        if others := [s for s in sources if s is not best]:
            checks.append(ask(others))
    if found := _clear(checks):
        return found

    problems = list(blocked)
    try:
        if new := find_more(text):
            checks.append(ask(new))
    except SourceBlocked as e:
        problems.append(e.reason)
    if found := _clear(checks):
        return found
    unsure = [c.reason for c in checks if c.verdict == Verdict.COULDNT_CHECK]
    if unsure or problems or not checks:
        reason = "; ".join(dict.fromkeys([*unsure, *problems])) or "There was no source"
        return Check(claim=text, verdict=Verdict.COULDNT_CHECK, reason=reason)
    return checks[-1]


def _clear(checks: Sequence[Check]) -> Check | None:
    """A source that disagrees counts more than one that agrees."""
    against = [c for c in checks if c.verdict == Verdict.DOESNT_MATCH]
    in_favor = [c for c in checks if c.verdict == Verdict.SUPPORTED]
    if not against:
        return in_favor[0] if in_favor else None
    reason = against[0].reason
    if in_favor:
        reason += ". Another source supports it"
    quotes = [q for c in [*against, *in_favor] for q in c.quotes]
    return against[0].model_copy(update={"reason": reason, "quotes": quotes})


def _best_source(text: str, sources: Sequence[Source]) -> Source:
    passages = [p for s in sources for p in split_source(s)]
    best = find_passages(text, passages, 1)
    return next((s for s in sources if best and s.id == best[0].source_id), sources[0])
