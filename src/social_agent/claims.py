"""List what a draft claims, and check every claim against the sources or the person's words."""

import re
from collections.abc import Callable, Iterable, Sequence
from typing import ClassVar, Literal

from pydantic import BaseModel

from social_agent.check import Check, Verdict, check_claim
from social_agent.conflict import really_disagree
from social_agent.model import Model, ModelError, ModelUnavailable
from social_agent.numbers import find_numbers
from social_agent.own_words import check_own_words
from social_agent.passages import NO_TAGS, SENTENCE_END, Quote, find_passages, split_source
from social_agent.sources import Page, Source
from social_agent.writing import speaks_of_self

Kind = Literal["fact", "own", "other"]
# Gives new sources, and what went wrong while looking for them
FindMore = Callable[[str], tuple[list[Source], list[str]]]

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
    example: ClassVar[str] = (
        '{"sentences": [{"number": 1, "kind": "own"}, {"number": 2, "kind": "fact"}]}'
    )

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


def words_of(idea: str, said: Sequence[str]) -> Source:
    """What the person said, in the form of a source. The idea is page 1."""
    pages = [Page(number=i, text=text) for i, text in enumerate([idea, *said], 1)]
    return Source(id="you", title="What you said", url="", pages=pages)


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


def with_context(pieces: Sequence[str]) -> list[tuple[str, str]]:
    """Each piece with the text it leans on."""
    found: list[tuple[str, str]] = []
    for piece in pieces:
        leans = found and _LEANS.search(piece)
        found.append((" ".join(found[-1]).strip() if leans else "", piece))
    return found


def list_claims(
    text: str, said: Sequence[str], model: Model, known: Iterable[Claim] = ()
) -> list[Claim]:
    """`known` claims are kept as they are, if their sentence and its context did not change."""
    pieces = split_draft(text)
    keys, before = with_context(pieces), {c.key: c for c in known}
    if all(key in before for key in keys):
        return [before[key] for key in keys]
    numbered = "\n".join(f"[{i}] {p}" for i, p in enumerate(pieces, 1))
    prompt = _SORT.format(
        said="\n".join(f"- {s}" for s in said) or "- nothing", sentences=numbered
    ).translate(NO_TAGS)
    try:
        kinds = {s.number: s.kind for s in model.ask(prompt, Kinds).sentences}
    except ModelUnavailable:
        raise
    except ModelError:  # then every sentence is checked
        kinds = {i: "own" if speaks_of_self(p) else "fact" for i, p in enumerate(pieces, 1)}

    claims: list[Claim] = []
    for i, (context, piece) in enumerate(keys):
        nearby = " ".join(pieces[max(0, i - 1) : i + 1])
        kind = _sure_kind(piece, kinds.get(i + 1, "other"), speaks_of_self(nearby))
        claim = Claim(text=piece, before=context, kind=kind)
        claims.append(before.get(claim.key, claim))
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
        found = _own(claim, words, sources, own_sources, model)
    else:

        def disagree(supports: Check, other: Check) -> bool:
            return really_disagree(claim.text, supports.quotes, other.quotes, model)

        found = _fact(claim.text, ask, disagree, sources, blocked, find_more)
    return claim.model_copy(
        update={"result": found.verdict, "reason": found.reason, "quotes": found.quotes}
    )


def _said_exactly(text: str, words: Source) -> Quote | None:
    """A whole sentence of the person. "I doubt we saved time" does not say "we saved time"."""
    if not speaks_of_self(text):
        return None
    for page in words.pages:
        for sentence in split_draft(page.text):
            if _bare(sentence) == _bare(text) and not sentence.endswith("?"):
                return Quote(text=sentence, source_id=words.id, page=page.number)
    return None


def _bare(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _own(
    claim: Claim,
    words: Source | None,
    sources: Sequence[Source],
    own_sources: Sequence[Source],
    model: Model,
) -> Check:
    if words and (quote := _said_exactly(claim.text, words)):
        return Check(
            claim=claim.text, verdict=Verdict.YOUR_WORDS, reason="You said it", quotes=[quote]
        )
    said = check_own_words(claim.text, words, model, claim.before) if words else None
    if said and said.verdict != Verdict.DOESNT_MATCH:
        return said
    if sources and not speaks_of_self(f"{claim.before} {claim.text}"):
        # An opinion or advice that comes from a source and not from the person
        shown = check_claim(claim.text, list(sources), model, context=claim.before)
        if shown.verdict == Verdict.SUPPORTED:
            return shown
    elif own_sources:
        shown = check_claim(claim.text, list(own_sources), model, context=claim.before)
        if shown.verdict == Verdict.SUPPORTED:
            reason = "Your own source shows it"
            return shown.model_copy(update={"verdict": Verdict.YOUR_WORDS, "reason": reason})
    return said or Check(
        claim=claim.text, verdict=Verdict.DOESNT_MATCH, reason="You didn't say this"
    )


def _fact(
    text: str,
    ask: Callable[[Sequence[Source]], Check],
    disagree: Callable[[Check, Check], bool],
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
    if found := _clear(checks, disagree):
        return found

    new, problems = find_more(text)
    if new:
        checks.append(ask(new))
    if found := _clear(checks, disagree):
        return found
    unsure = [c.reason for c in checks if c.verdict == Verdict.COULDNT_CHECK]
    if unsure or problems or blocked or not checks:
        reason = "; ".join(dict.fromkeys([*unsure, *problems, *blocked])) or "There was no source"
        return Check(claim=text, verdict=Verdict.COULDNT_CHECK, reason=reason)
    return checks[-1]


def _clear(checks: Sequence[Check], disagree: Callable[[Check, Check], bool]) -> Check | None:
    """A source that disagrees counts more than one that agrees."""
    against = [c for c in checks if c.verdict == Verdict.DOESNT_MATCH]
    in_favor = [c for c in checks if c.verdict == Verdict.SUPPORTED]
    # With many sources, one that speaks of something else is easily taken for a disagreement
    if in_favor:
        against = [c for c in against if disagree(in_favor[0], c)]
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
