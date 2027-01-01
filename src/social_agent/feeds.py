"""Read the entries of a feed: RSS, Atom and the old RDF form."""

import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.entities import html5

from lxml import etree

_BLOCK = re.compile(r"</?(?:p|br|div|li|ul|ol|h\d|tr|td|pre|blockquote)\b[^<>]*>", re.IGNORECASE)
# Each of them stops at the next "<", so that a broken text takes no longer than a good one
_TAG = re.compile(r"</?[a-zA-Z][^<>]*>|<!--(?:(?!<!--|-->).)*-->", re.DOTALL)
# XML does not know &nbsp; or &eacute;. After one of them the parser loses other signs too
_NAMED = re.compile(rb"&(?!(?:amp|lt|gt|quot|apos);)([a-zA-Z][a-zA-Z0-9]{1,31});")


def entries_of(content: bytes) -> list[etree._Element] | None:
    """The entries of a feed, or None if this is no feed. Many feeds have small mistakes, so those
    are forgiven. Nothing that a feed names is loaded or filled in."""
    parser = etree.XMLParser(
        recover=True, resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
    )
    try:
        top = etree.fromstring(_NAMED.sub(_number, content.strip()), parser)
    except (etree.XMLSyntaxError, ValueError):
        return None
    if top is None or etree.QName(top).localname not in ("rss", "feed", "RDF"):
        return None
    found = list(top.iter("{*}item", "{*}entry"))
    with_link = [e for e in found if inside(e, "title")]
    broken = len(parser.error_log) > 0
    return None if broken and not with_link else found


def inside(entry: etree._Element, *names: str) -> str:
    """The text of the first of these that has one."""
    for name in names:
        for part in entry.iterchildren(f"{{*}}{name}"):
            if text := "".join(part.itertext(etree.Element)).strip():
                return text
    return ""


def _number(name: re.Match[bytes]) -> bytes:
    signs = html5.get(f"{name[1].decode()};", "")
    return "".join(f"&#{ord(c)};" for c in signs).encode() or name[0]


def when(text: str) -> float | None:
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return read(text.strip()).timestamp()
        except (ValueError, TypeError, OverflowError):
            continue
    return None


def plain_text(text: str) -> str:
    """Feeds wrap their text in HTML, and some of them twice."""
    for _ in range(2):
        text = unescape(_TAG.sub("", _BLOCK.sub(" ", text)))
    return " ".join(text.split())
