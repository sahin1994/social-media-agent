"""Read a web page or a PDF into text, or say plainly why it could not be read."""

import logging
import re
import time
from threading import Lock

import httpx
import pypdfium2
import trafilatura
from pydantic import BaseModel

logging.getLogger("trafilatura").setLevel(logging.CRITICAL)  # we report failures ourselves

MAX_BYTES = 20_000_000
MAX_SECONDS = 20
_pdf_lock = Lock()  # the PDF library crashes when two threads use it at once
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; page-reader)"}
_ROBOT_CHECK = re.compile(
    r"verify(?:ing)? (?:that )?(?:your browser|you are (?:a )?human)|checking your browser"
    r"|just a moment|are you a robot|captcha|access denied|enable javascript",
    re.IGNORECASE,
)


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


class SourceBlocked(Exception):
    """The source could not be read, so nothing can be said about what it contains."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def open_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    # One dead server address must not use up the whole time: the next address is tried after 4 s
    timeout = httpx.Timeout(MAX_SECONDS, connect=4)
    return httpx.Client(
        headers=_HEADERS, follow_redirects=True, timeout=timeout, transport=transport
    )


def read_source(id: str, title: str, url: str, client: httpx.Client) -> Source:
    content, kind, encoding = _download(url, client)
    if content.startswith(b"%PDF"):
        return Source(id=id, title=title, url=url, pages=_pdf_pages(content))

    html = content.decode(encoding, errors="replace")
    if kind in ("text/plain", "text/markdown") and html.strip():
        return Source(id=id, title=title, url=url, pages=[Page(number=None, text=html)])

    text = trafilatura.extract(html, include_tables=True, include_comments=False) or ""
    full_text = trafilatura.html2txt(html) if html.strip() else ""
    # Only a short page can be a robot check. A long one may be an article about them.
    if len(full_text) < 1500 and _ROBOT_CHECK.search(full_text):
        raise SourceBlocked("The site showed a robot check")
    if not text and not full_text:
        raise SourceBlocked("The page was empty")
    return Source(
        id=id, title=title, url=url, pages=[Page(number=None, text=text)], full_text=full_text
    )


def _download(url: str, client: httpx.Client) -> tuple[bytes, str, str]:
    """The content, its type and its text encoding."""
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
            return bytes(content), kind, reply.charset_encoding or "utf-8"
    except httpx.TimeoutException as e:
        raise SourceBlocked("The site was too slow") from e
    except httpx.HTTPError as e:
        raise SourceBlocked("The site could not be reached") from e


def join_split_words(text: str) -> str:
    """The PDF reader puts one of two marks where a word was split at the end of a line."""
    return re.sub(r"[\ufffe\x02]\s*", "", text)


def _pdf_pages(content: bytes) -> list[Page]:
    with _pdf_lock:
        try:
            with pypdfium2.PdfDocument(content) as pdf:
                raw = [p.get_textpage().get_text_bounded() for p in pdf]
        except pypdfium2.PdfiumError as e:
            raise SourceBlocked("The PDF could not be opened") from e
    texts = [join_split_words(t) for t in raw]
    if not any(t.strip() for t in texts):
        raise SourceBlocked("The PDF has no text, so it is probably a scan")
    return [Page(number=i, text=t) for i, t in enumerate(texts, 1)]
