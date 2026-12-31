"""Cut a source into passages, and find the ones most likely to be about a claim."""

import re
import sqlite3
from contextlib import closing

from pydantic import BaseModel

from social_agent.numbers import find_numbers, missing_numbers
from social_agent.sources import Source

MAX_CHARS = 1000
MAX_SENTENCE = 400  # tables without sentence ends are cut into pieces of this size
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'“‘(\[]?[A-Z0-9])")
# A full stop that ends no sentence. ui/src/editor/sentences.ts has the same rules
_SHORT_FORM = re.compile(r"\b(?:vs|e\.g|i\.e|al|Dr|Mr|Mrs|Ms|approx|[A-Z])\.$")
_BEFORE_NUMBER = re.compile(
    r"\b(?:Fig|No|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.$"  # "Dec. 10", "No. 5"
)
_MONTH = re.compile(r"\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.$")
_NEW_BLOCK = re.compile(r"[-*•|#>]|\d+[.)]\s")  # a list item, table row or heading
_COMMON = frozenset(
    "a about an and are as at be been but by can did do does for from had has have how if in into "
    "is it its more most no not of on or our so than that the their them then there these they "
    "this to up was we were what when which who will with would you your".split()
)


NO_TAGS = str.maketrans("<>", "  ")  # without these signs a text cannot close its box in a prompt


class Quote(BaseModel):
    text: str
    source_id: str
    page: int | None


class Passage(BaseModel):
    source_id: str
    page: int | None
    sentences: list[str]

    @property
    def text(self) -> str:
        return " ".join(self.sentences)


def split_source(source: Source, full: bool = False) -> list[Passage]:
    """Passages of up to 1,000 characters. Neighbors share a sentence, so no fact is cut in two.

    With `full`, the rest of the page: menus, dates and notes that the clean text leaves out.
    """
    pages = [(None, _rest(source))] if full else [(p.number, p.text) for p in source.pages]
    return [
        Passage(source_id=source.id, page=number, sentences=sentences)
        for number, page in pages
        for sentences in _join(_sentences(page, by_line=number is None))
    ]


def numbered_sentences(source: Source) -> list[Quote]:
    """The whole source in order. A sentence that comes back, such as a page header, counts once."""
    found: dict[str, Quote] = {}
    for page in source.pages:
        for text in _sentences(page.text, by_line=page.number is None):
            found.setdefault(text, Quote(text=text, source_id=source.id, page=page.number))
    return list(found.values())


def _rest(source: Source) -> str:
    rest = " ".join(source.full_text.split())
    if rest:
        for page in source.pages:
            for sentence in _sentences(page.text, by_line=True):
                if len(sentence) > 10:
                    rest = rest.replace(sentence, "\n")
    # Single words left over from menus are of no use
    lines = (line.strip() for line in rest.splitlines())
    return "\n".join(x for x in lines if len(x.split()) > 2 or any(c.isdigit() for c in x))


def cut_sentences(line: str, of_source: bool = False) -> list[str]:
    """Each sentence is an exact piece of the line.

    In a source only a date is kept together. With the other rules the model judged three
    claims of the claim test worse.
    """
    found, start = [], 0
    for end in _SENTENCE_END.finditer(line):
        before = line[start : end.start()]
        short = not of_source and _SHORT_FORM.search(before)
        number = _MONTH if of_source else _BEFORE_NUMBER
        if short or (line[end.end()].isdigit() and number.search(before)):
            continue
        found.append(before)
        start = end.end()
    return [*found, line[start:]]


def _sentences(text: str, by_line: bool = False) -> list[str]:
    # On a web page a new line is a new paragraph or table row. In a PDF it is only a line end.
    blocks = _blocks(text) if by_line else [text]
    found = []
    for block in blocks:
        for sentence in cut_sentences(" ".join(block.split()), of_source=True):
            while len(sentence) > MAX_SENTENCE:
                cut = sentence.rfind(" ", 0, MAX_SENTENCE + 1)
                cut = cut if cut > 0 else MAX_SENTENCE
                found.append(sentence[:cut])
                sentence = sentence[cut:].lstrip()
            if sentence:
                found.append(sentence)
    return found


def _blocks(text: str) -> list[str]:
    """Lines, with sentences put back together that were wrapped at a fixed width."""
    blocks: list[str] = []
    last = ""
    for line in map(str.strip, text.splitlines()):
        wrapped = last and line and last[-1] not in ".!?:|" and not _NEW_BLOCK.match(line)
        if wrapped and (line[0].islower() or 60 <= len(last) <= 100):
            blocks[-1] += f" {line}"
        elif line:
            blocks.append(line)
        last = line
    return blocks


def _join(sentences: list[str]) -> list[list[str]]:
    passages: list[list[str]] = []
    current, length = [], 0
    for s in sentences:
        if current and length + len(s) > MAX_CHARS:
            passages.append(current)
            current = [current[-1]]
            length = len(current[0]) + 1
        current.append(s)
        length += len(s) + 1
    if current:
        passages.append(current)
    return passages


def find_passages(claim: str, passages: list[Passage], limit: int = 5) -> list[Passage]:
    """The best passages first, judged by shared words and by the claim's numbers."""
    scores = _word_scores(claim, passages)
    wanted = len(find_numbers(claim))
    if wanted:
        for i, p in enumerate(passages):
            if shared := wanted - len(missing_numbers(claim, p.text)):
                scores[i] = scores.get(i, 0) + shared / wanted
    best = sorted(scores, key=lambda i: (-scores[i], i))[:limit]
    return [passages[i] for i in best]


def _word_scores(claim: str, passages: list[Passage]) -> dict[int, float]:
    """How well each passage's words match, from 0 to 1. SQLite does the search."""
    words = {w for w in re.findall(r"[^\W_]+", claim.lower()) if w not in _COMMON}
    if not words or not passages:
        return {}
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE p USING fts5(text, tokenize='porter unicode61')")
        db.executemany(
            "INSERT INTO p(rowid, text) VALUES (?, ?)",
            ((i, p.text) for i, p in enumerate(passages)),
        )
        rows = db.execute(
            "SELECT rowid, -rank FROM p WHERE p MATCH ?", (" OR ".join(f'"{w}"' for w in words),)
        ).fetchall()
    top = max((score for _, score in rows), default=0)
    return {i: score / top if top else 0 for i, score in rows}
