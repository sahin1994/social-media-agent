"""Read a web page or a PDF into text, or say plainly why it could not be read."""

import codecs
import logging
import re
import time
from html import unescape
from threading import Lock

import httpx
import pypdfium2
import trafilatura
from pydantic import BaseModel

from social_agent.feeds import entries_of, inside, plain_text
from social_agent.web import MAX_SECONDS, SourceBlocked, check_address

logging.getLogger("trafilatura").setLevel(logging.CRITICAL)  # we report failures ourselves

MAX_BYTES = 20_000_000
MIN_CHARS = 60  # less than this is a page that did not load
_pdf_lock = Lock()  # the PDF library crashes when two threads use it at once
_ROBOT_CHECK = re.compile(
    r"verify(?:ing)? (?:that )?(?:your browser|you are (?:a )?human)|checking your browser"
    r"|just a moment|are you a robot|captcha|access denied|enable javascript",
    re.IGNORECASE,
)

_SIGN_IN = re.compile(r"(?:subscribe|sign in|log in|register) to (?:continue|read)", re.IGNORECASE)
_ARXIV = re.compile(r"https?://(?:www\.)?arxiv\.org/abs/([\w./-]+)")
_CHANGES = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/commits/?")
_CUT = re.compile(r"\.\.\.|\u2026")
_CHARSET = re.compile(rb"<meta[^>]+charset=[\"']?([\w-]+)", re.IGNORECASE)


class Page(BaseModel):
    number: int | None  # None for a web page
    text: str


class Source(BaseModel):
    """`full_text` is a web page with its menus and side notes. A PDF has none."""

    id: str
    title: str
    url: str
    pages: list[Page]
    full_text: str = ""


def read_source(id: str, title: str, url: str, client: httpx.Client) -> Source:
    """An empty title, or one that a search engine cut, is taken from the page."""
    if changes := _CHANGES.fullmatch(url):
        return _read_changes(id, changes[1], url, client)
    given, title = title, "" if _CUT.search(title) else title
    address = check_address(url)
    unnamed = f"{address.host}{address.path}".rstrip("/")
    # The summary page of a paper holds only its summary, so the paper itself is read
    paper = _ARXIV.match(url)
    read_from = f"https://arxiv.org/pdf/{paper[1]}" if paper else url
    content, kind, charset = download(read_from, client)
    if content.startswith(b"%PDF"):
        own_title, pages = _read_pdf(content)
        if paper and not title:
            title = _paper_title(url, client)
        return Source(id=id, title=title or own_title or given or unnamed, url=url, pages=pages)

    html = content.decode(_encoding(content, charset), errors="replace")
    if kind in ("text/plain", "text/markdown") and html.strip():
        title = title or given or unnamed
        return Source(id=id, title=title, url=url, pages=[Page(number=None, text=html)])

    text = trafilatura.extract(html, include_tables=True, include_comments=False) or ""
    full_text = trafilatura.html2txt(html) if html.strip() else ""
    # Only a short page can be a robot check. A long one may be an article about them.
    if len(full_text) < 1500 and _ROBOT_CHECK.search(full_text):
        raise SourceBlocked("The site showed a robot check")
    if len(full_text) < 1500 and _SIGN_IN.search(full_text):
        raise SourceBlocked("The site asks people to sign in or subscribe")
    if not text and not full_text:
        raise SourceBlocked("The page was empty")
    if max(len(text), len(full_text)) < MIN_CHARS:
        raise SourceBlocked("The page had almost no text")
    if not title:
        about = trafilatura.extract_metadata(html)
        title = (about and about.title) or given or unnamed
    return Source(
        id=id, title=title, url=url, pages=[Page(number=None, text=text)], full_text=full_text
    )


def _read_changes(id: str, repo: str, url: str, client: httpx.Client) -> Source:
    """The page itself shows its list only in a browser, but its feed has every message."""
    entries = entries_of(download(f"https://github.com/{repo}/commits.atom", client)[0])
    lines = [
        f"{inside(e, 'updated')[:10]}: {plain_text(inside(e, 'content') or inside(e, 'title'))}"
        for e in entries or []
    ]
    if not lines:
        raise SourceBlocked("GitHub sent no list of changes")
    page = Page(number=None, text="\n\n".join(lines))
    return Source(id=id, title=f"Changes in {repo}", url=url, pages=[page])


def _paper_title(url: str, client: httpx.Client) -> str:
    try:
        page = download(url, client)[0].decode(errors="replace")
    except SourceBlocked:  # the paper itself was read, so a missing title is no reason to stop
        return ""
    found = re.search(r"<title>\[[^\]]*\]\s*(.*?)</title>", page, re.DOTALL)
    return " ".join(unescape(found[1]).split()) if found else ""


def download(url: str, client: httpx.Client) -> tuple[bytes, str, str]:
    """The content, its type and the text encoding the site names, if any."""
    deadline = time.monotonic() + MAX_SECONDS
    content = bytearray()
    try:
        with client.stream("GET", url) as reply:
            if reply.status_code in (401, 403, 405, 429, 451):
                raise SourceBlocked(f"The site refused ({reply.status_code})")
            if reply.status_code >= 400:
                raise SourceBlocked(f"The site answered with error {reply.status_code}")
            for part in reply.iter_bytes():
                content += part
                if len(content) > MAX_BYTES:
                    raise SourceBlocked("The page is too large")
                if time.monotonic() > deadline:
                    raise SourceBlocked("The site was too slow")
            kind = reply.headers.get("content-type", "").partition(";")[0].strip().lower()
            return bytes(content), kind, reply.charset_encoding or ""
    except httpx.TimeoutException as e:
        raise SourceBlocked("The site was too slow") from e
    except httpx.HTTPError as e:
        raise SourceBlocked("The site could not be reached") from e


def _encoding(content: bytes, charset: str) -> str:
    in_page = _CHARSET.search(content, 0, 2048)
    for name in (charset, in_page[1].decode() if in_page else ""):
        try:
            return codecs.lookup(name).name
        except LookupError:
            continue
    return "utf-8"


def join_split_words(text: str) -> str:
    """The PDF reader puts one of two marks where a word was split at the end of a line."""
    return re.sub(r"[\ufffe\x02]\s*", "", text)


def _read_pdf(content: bytes) -> tuple[str, list[Page]]:
    """Its title, if the file names one, and its pages."""
    with _pdf_lock:
        try:
            with pypdfium2.PdfDocument(content) as pdf:
                title = " ".join(pdf.get_metadata_value("Title").split())
                raw = [p.get_textpage().get_text_bounded() for p in pdf]
        except pypdfium2.PdfiumError as e:
            raise SourceBlocked("The PDF could not be opened") from e
    texts = [join_split_words(t) for t in raw]
    if not any(t.strip() for t in texts):
        raise SourceBlocked("The PDF has no text, so it is probably a scan")
    return title, [Page(number=i, text=t) for i, t in enumerate(texts, 1)]
