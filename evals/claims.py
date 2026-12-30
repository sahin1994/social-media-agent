"""The claims used to test the checker, and the public sources they are about.

Check a set with: uv run python -m evals.claims first
"""

import hashlib
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from enum import StrEnum
from pathlib import Path

import httpx
from pydantic import BaseModel

from social_agent.sources import Source, read_source
from social_agent.web import open_client

FOLDER = Path(__file__).parent / "claim_sets"
SAVED = Path(__file__).parent.parent / "data" / "sources"  # full texts stay out of Git
MOST_PER_SOURCE = 5
FEWEST_SOURCES = 10


class Label(StrEnum):
    supported = "supported"
    wrong_number = "wrong_number"
    wrong_meaning = "wrong_meaning"
    not_in_source = "not_in_source"


MIX = {
    "first": dict(zip(Label, (20, 10, 10, 10), strict=True)),
    "hidden": dict(zip(Label, (40, 20, 20, 20), strict=True)),
}


class Claim(BaseModel):
    id: str
    text: str
    source_id: str


class SourceLink(BaseModel):
    id: str
    title: str
    url: str
    fingerprint: str  # shows whether the source is still the one the claims were written from


def load_claims(set_name: str) -> list[Claim]:
    lines = (FOLDER / f"{set_name}.jsonl").read_text().splitlines()
    return [Claim.model_validate_json(line) for line in lines if line.strip()]


def load_labels(path: Path) -> dict[str, Label]:
    return {claim_id: Label(label) for claim_id, label in json.loads(path.read_text()).items()}


def load_links() -> dict[str, SourceLink]:
    links = [SourceLink(**link) for link in json.loads((FOLDER / "sources.json").read_text())]
    return {link.id: link for link in links}


def fingerprint(source: Source) -> str:
    # Only the article: menus and side notes change every day
    text = "\n".join(p.text for p in source.pages)
    return hashlib.sha256(text.encode()).hexdigest()


def get_source(link: SourceLink, client: httpx.Client | None = None) -> Source:
    """The source as it was when the claims were written. Downloaded once, then kept."""
    saved = SAVED / f"{link.id}.json"
    if saved.exists():
        source = Source.model_validate_json(saved.read_text())
    else:
        source = read_source(link.id, link.title, link.url, client or open_client())
    if fingerprint(source) != link.fingerprint:
        raise ValueError(f"{link.id} has changed since the claims were written: {link.url}")
    if not saved.exists():
        SAVED.mkdir(parents=True, exist_ok=True)
        saved.write_text(source.model_dump_json())
    return source


def problems(
    set_name: str, claims: list[Claim], labels: dict[str, Label], links: dict[str, SourceLink]
) -> list[str]:
    """Everything that makes the set unfit, in words."""
    found = []
    mix, counts = MIX[set_name], Counter(labels.values())
    if len(claims) != sum(mix.values()):
        found.append(f"{sum(mix.values())} claims needed, found {len(claims)}")
    found += [
        f"{needed} {label} needed, found {counts[label]}"
        for label, needed in mix.items()
        if counts[label] != needed
    ]

    per_source = Counter(c.source_id for c in claims)
    found += [
        f"{source} has {n} claims, at most {MOST_PER_SOURCE} claims from one source"
        for source, n in per_source.items()
        if n > MOST_PER_SOURCE
    ]
    if len(per_source) < FEWEST_SOURCES:
        found.append(f"at least {FEWEST_SOURCES} sources needed, found {len(per_source)}")

    ids: set[str] = set()
    texts: set[str] = set()
    for c in claims:
        text = re.sub(r"\W+", " ", c.text.lower()).strip()
        if text in texts:
            found.append(f"{c.id} repeats an earlier claim")
        if c.id in ids:
            found.append(f"{c.id} is used twice")
        if c.source_id not in links:
            found.append(f"{c.id} has the unknown source {c.source_id}")
        if c.id not in labels:
            found.append(f"{c.id} has no label")
        texts.add(text)
        ids.add(c.id)
    return found + [f"{i} has a label but no claim" for i in labels if i not in ids]


def main(set_name: str) -> int:
    claims, links = load_claims(set_name), load_links()
    found = problems(set_name, claims, load_labels(FOLDER / f"{set_name}-expected.json"), links)

    def unreadable(source_id: str) -> str | None:
        try:
            get_source(links[source_id])
        except Exception as e:
            return f"{source_id}: {e}"
        return None

    used = sorted({c.source_id for c in claims} & links.keys())
    with ThreadPoolExecutor(4) as pool:
        found += [p for p in pool.map(unreadable, used) if p]
    print(*found, sep="\n", end="\n" if found else "")
    print(f"{len(claims)} claims, {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
