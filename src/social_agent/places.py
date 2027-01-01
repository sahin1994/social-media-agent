"""Read what is new at the places the person chose: feeds, lists of papers, repos and folders.

Nothing here knows the person's topics, and no model is asked. A place that cannot be read raises
`SourceBlocked` with the reason, so that "nothing new" and "not reachable" are never mixed up.
"""

import json
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Literal

import httpx
from lxml import etree, html
from pydantic import BaseModel

from social_agent.profile import Place
from social_agent.sources import download
from social_agent.web import SourceBlocked, check_address

MAX_DAYS = 14  # older than this is not news any more
DAY = 24 * 3600
MAX_TITLE = 300  # characters
MAX_TEXT = 1500
MAX_NOTES = 50  # the newest of a folder
MAX_FILES = 20_000  # looked at in a folder, so that a whole disk does not take forever
MAX_NOTE_BYTES = 100_000
_BLOCK = re.compile(r"</?(?:p|br|div|li|ul|ol|h\d|tr|td|pre|blockquote)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"</?[a-zA-Z][^>]*>|<!--.*?-->", re.DOTALL)
_HEAD = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)  # settings at the top of a note
_MARKS = re.compile(r"^(?:#+|>|[-*+]) +|[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", re.MULTILINE)
_PAPER = re.compile(r"\d{4}\.\d{4,5}")
_ABSTRACT = re.compile(r"\A.*?Abstract:\s*", re.DOTALL)
_DULL = re.compile(r"(?:merge|bump|chore|ci|style|wip|release|revert)\b|v?\d+\.\d+", re.IGNORECASE)

# "feat(search): " at the start of a change, and "(#123)" at its end, which GitHub may have cut
_CLUTTER = re.compile(r"^\w+(?:\([^)]*\))?!?:\s+|\s*(?:\(#\d+\)?)?\s*(?:\u2026|\.\.\.)?$")

Sent = Callable[[str, str], None]


class Item(BaseModel):
    kind: Literal["news", "papers", "repo", "folder"]
    title: str
    url: str
    text: str = ""
    at: float | None = None  # None when the place names no day
    place: str


def read_place(place: Place, client: httpx.Client, sent: Sent, now: float = 0) -> list[Item]:
    """The newest first. `sent` is told the site and the address before anything is asked."""
    now = now or time.time()

    def get(address: str) -> tuple[bytes, str]:
        url = check_address(address)
        sent(url.host, str(url))
        return download(str(url), client)[:2]

    match place.kind:
        case "news":
            items = _news(place, get)
        case "papers":
            items = _daily(get) if place.where == "daily" else _arxiv(place, get)
        case "repo":
            items = _repo(place, get, now)
        case "folder":
            items = _folder(place, now)
    for item in items:
        if item.at is not None and item.at > now + DAY:
            item.at = None
    fresh = [i for i in items if i.at is None or i.at > now - MAX_DAYS * DAY]
    return sorted(fresh, key=lambda i: i.at or 0, reverse=True)


Get = Callable[[str], tuple[bytes, str]]


def _news(place: Place, get: Get) -> list[Item]:
    address = place.where
    content, kind = get(address)
    entries = _entries(content)
    if entries is None and "html" in kind:
        address = _feed_of(content, address)
        entries = _entries(get(address)[0])
    if entries is None:
        raise SourceBlocked("There is no feed at this address")
    name = check_address(place.where).host.removeprefix("www.")
    return _items(entries, "news", name, address)


def _arxiv(place: Place, get: Get) -> list[Item]:
    address = f"https://rss.arxiv.org/rss/{place.where}"
    entries = _entries(get(address)[0])
    if entries is None:
        raise SourceBlocked("arXiv sent no feed")
    new = [e for e in entries if not _inside(e, "announce_type").startswith("replace")]
    items = _items(new, "papers", f"arXiv {place.where}", address)
    for item in items:
        item.text = _ABSTRACT.sub("", item.text)
    return items


def _daily(get: Get) -> list[Item]:
    try:
        found = json.loads(get("https://huggingface.co/api/daily_papers?limit=100")[0])
    except ValueError:
        found = None
    if not isinstance(found, list):
        raise SourceBlocked("Hugging Face sent no list of papers")
    items = []
    for entry in found:
        paper = entry.get("paper") if isinstance(entry, dict) else None
        if not isinstance(paper, dict) or not _PAPER.fullmatch(str(paper.get("id"))):
            continue
        if title := _plain(str(paper.get("title") or ""))[:MAX_TITLE]:
            items.append(
                Item(
                    kind="papers",
                    title=title,
                    url=f"https://arxiv.org/abs/{paper['id']}",
                    text=_plain(str(paper.get("summary") or ""))[:MAX_TEXT],
                    at=_when(
                        str(paper.get("submittedOnDailyAt") or paper.get("publishedAt") or "")
                    ),
                    place="Hugging Face daily papers",
                )
            )
    return items


def _repo(place: Place, get: Get, now: float) -> list[Item]:
    """One item for the whole repo: a single change is too small for a post."""
    address = f"https://github.com/{place.where}"
    try:
        entries = _entries(get(f"{address}/commits.atom")[0])
    except SourceBlocked as e:
        if "404" in e.reason:
            raise SourceBlocked("There is no such repo, or it is private") from e
        raise
    if entries is None:
        raise SourceBlocked("GitHub sent no list of changes")
    changes = [(_plain(_inside(e, "title")), _when(_inside(e, "updated"))) for e in entries]
    kept = [
        (title, at)
        for title, at in changes
        if title and at and at > now - MAX_DAYS * DAY and not _DULL.match(title)
    ]
    if not kept:
        return []
    return [
        Item(
            kind="repo",
            title=f"What changed in {place.where.partition('/')[2]}",
            url=address,
            text=". ".join(_CLUTTER.sub("", title) for title, _ in kept)[:MAX_TEXT],
            at=max(at for _, at in kept),
            place=place.where,
        )
    ]


def _folder(place: Place, now: float) -> list[Item]:
    top = Path(place.where)
    if not top.is_dir():
        raise SourceBlocked("The folder is not there")
    found: list[tuple[float, Path]] = []
    looked = 0
    # Links are not followed, so nothing outside the folder is read
    for folder, folders, files in os.walk(top):
        folders[:] = [f for f in folders if not f.startswith(".") and f != "node_modules"]
        for name in files:
            looked += 1
            path = Path(folder, name)
            if name.startswith(".") or path.suffix.lower() not in (".md", ".txt"):
                continue
            if not path.is_symlink() and (at := path.stat().st_mtime) > now - MAX_DAYS * DAY:
                found.append((at, path))
        if looked > MAX_FILES:
            break
    notes = (_note(path, at, top.name) for at, path in sorted(found, reverse=True)[:MAX_NOTES])
    return [note for note in notes if note]


def _note(path: Path, at: float, place: str) -> Item | None:
    try:
        with path.open("rb") as file:
            text = file.read(MAX_NOTE_BYTES).decode(errors="replace")
    except OSError:  # gone in the meantime, or not for us
        return None
    text = _MARKS.sub("", _HEAD.sub("", text.replace("\r\n", "\n"))).strip()
    title, _, rest = text.partition("\n")
    if not title:
        return None
    return Item(
        kind="folder",
        title=title.strip()[:MAX_TITLE],
        url=path.as_uri(),
        text=" ".join(rest.split())[:MAX_TEXT],
        at=at,
        place=place,
    )


def _entries(content: bytes) -> list[etree._Element] | None:
    """The entries of a feed, or None if this is no feed. Many feeds have small mistakes, so those
    are forgiven. Nothing that a feed names is loaded or filled in."""
    parser = etree.XMLParser(
        recover=True, resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
    )
    try:
        top = etree.fromstring(content.strip(), parser)
    except (etree.XMLSyntaxError, ValueError):
        return None
    if top is None or etree.QName(top).localname not in ("rss", "feed", "RDF"):
        return None
    found = list(top.iter("{*}item", "{*}entry"))
    with_link = [e for e in found if _inside(e, "title")]
    broken = len(parser.error_log) > 0
    return None if broken and not with_link else found


def _inside(entry: etree._Element, *names: str) -> str:
    """The text of the first of these that has one."""
    for name in names:
        for part in entry.iterchildren(f"{{*}}{name}"):
            if text := "".join(part.itertext(etree.Element)).strip():
                return text
    return ""


def _items(
    entries: list[etree._Element], kind: Literal["news", "papers"], place: str, feed: str
) -> list[Item]:
    items = []
    for entry in entries:
        title = _plain(_inside(entry, "title"))[:MAX_TITLE]
        try:
            url = str(check_address(httpx.URL(feed).join(_link(entry))))
        except (SourceBlocked, httpx.InvalidURL):
            continue
        if title and _link(entry):
            items.append(
                Item(
                    kind=kind,
                    title=title,
                    url=url,
                    text=_plain(_inside(entry, "description", "summary", "content", "encoded"))[
                        :MAX_TEXT
                    ],
                    at=_when(_inside(entry, "pubDate", "published", "updated", "date")),
                    place=place,
                )
            )
    return items


def _link(entry: etree._Element) -> str:
    for link in entry.iterchildren("{*}link"):
        if link.get("rel", "alternate") == "alternate" and (
            found := (link.get("href") or link.text or "").strip()
        ):
            return found
    return ""


def _feed_of(page: bytes, address: str) -> str:
    """The feed that a normal page names in its head."""
    try:
        links = html.fromstring(page).iter("link")
    except (etree.LxmlError, ValueError):
        links = iter(())
    for link in links:
        if link.get("type") in ("application/rss+xml", "application/atom+xml"):
            try:
                found = str(check_address(httpx.URL(address).join(link.get("href") or "")))
            except (SourceBlocked, httpx.InvalidURL):
                continue
            if found != address:
                return found
    raise SourceBlocked("There is no feed at this address")


def _when(text: str) -> float | None:
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return read(text.strip()).timestamp()
        except (ValueError, TypeError, OverflowError):
            continue
    return None


def _plain(text: str) -> str:
    """Feeds wrap their text in HTML, and some of them twice."""
    for _ in range(2):
        text = unescape(_TAG.sub("", _BLOCK.sub(" ", text)))
    return " ".join(text.split())
