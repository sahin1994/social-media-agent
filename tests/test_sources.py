from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from helpers import client, make_pdf

from social_agent import sources
from social_agent.sources import read_source
from social_agent.web import SourceBlocked, open_client

PARAGRAPH = "The study followed 1,214 runs and looked at how often the same repair came back. " * 6
ARTICLE = f"""<html><head><title>Repairs</title></head><body>
<nav><a href="/">Menu</a> <a href="/about">About us</a></nav>
<article><h1>Repairs</h1><p>{PARAGRAPH}</p>
<table><tr><th>Group</th><th>Share</th></tr><tr><td>Failed</td><td>62%</td></tr></table>
<p>{PARAGRAPH}</p></article></body></html>"""


def test_reads_the_article_and_keeps_the_full_page_text():
    s = read_source("a", "A", "https://example.com/a", client(ARTICLE))
    [page] = s.pages
    assert page.number is None
    assert "The study followed 1,214 runs" in page.text
    assert "62%" in page.text  # tables are kept
    assert "Menu" not in page.text
    assert "Menu" in s.full_text


def test_pdf_keeps_page_numbers():
    pdf = make_pdf("First page text", "Second page text")
    s = read_source("b", "B", "https://example.com/b", client(pdf, kind="application/pdf"))
    assert [(p.number, p.text) for p in s.pages] == [
        (1, "First page text"),
        (2, "Second page text"),
    ]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (client("no", status=403), "refused"),
        (client("no", status=405), "refused"),
        (client("gone", status=404), "404"),
        (client("", status=202), "empty"),
        (client("<html><body><p>Verifying your browser</p></body></html>"), "robot"),
        (client("<html><body><p>Loading...</p></body></html>"), "almost no text"),
        (client("<html><body><p>Subscribe to read this article</p></body></html>"), "sign in"),
        (client(make_pdf(""), kind="application/pdf"), "no text"),
        (client(b"%PDF-1.4 broken", kind="application/pdf"), "could not be opened"),
    ],
)
def test_a_refusal_is_blocked_not_empty(reply, reason):
    with pytest.raises(SourceBlocked, match=reason):
        read_source("c", "C", "https://example.com/c", reply)


def test_an_article_about_bot_checks_is_not_blocked():
    text = "Many sites show a page saying verify you are human before anything else. " * 40
    page = f"<html><body><article><p>{text}</p></article></body></html>"
    s = read_source("d", "D", "https://example.com/d", client(page))
    assert "verify you are human" in s.pages[0].text


@pytest.mark.parametrize("mark", ["\ufffe", "\x02"])
def test_a_word_split_at_a_line_end_is_joined(mark):
    assert sources.join_split_words(f"the same re{mark}\r\npair") == "the same repair"


def test_several_pdfs_can_be_read_at_the_same_time():
    # The PDF library crashes the whole program when two threads use it at once
    pdf = client(make_pdf(*(f"Page {i}" for i in range(40))), kind="application/pdf")
    with ThreadPoolExecutor(8) as pool:
        read = pool.map(
            lambda i: read_source(str(i), "P", "https://example.com/p", pdf), range(100)
        )
        assert {len(s.pages) for s in read} == {40}


def test_a_plain_text_file_is_read_as_it_is():
    notes = "# Notes\n1,214 runs"
    s = read_source("t", "T", "https://example.com/t.md", client(notes, kind="text/plain"))
    assert s.pages[0].text == notes


@pytest.mark.parametrize(
    ("kind", "encoding"), [("text/html", "cp1252"), ("text/html; charset=nonsense", "utf-8")]
)
def test_the_text_encoding_is_found(kind, encoding):
    page = ARTICLE.replace("<head>", f'<head><meta charset="{encoding}">').replace("62%", "£5m")
    s = read_source("g", "G", "https://example.com/g", client(page.encode(encoding), kind=kind))
    assert "£5m" in s.pages[0].text


def test_a_site_that_cannot_be_reached_is_blocked():
    def fail(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(SourceBlocked, match="could not be reached"):
        read_source("e", "E", "https://example.com/e", open_client(httpx.MockTransport(fail)))


def test_a_dead_server_address_is_given_up_quickly():
    # A site can have several addresses, and each one gets this long to answer
    assert open_client().timeout.connect <= 5


def test_a_huge_page_is_dropped(monkeypatch):
    monkeypatch.setattr(sources, "MAX_BYTES", 1000)
    with pytest.raises(SourceBlocked, match="too large"):
        read_source("f", "F", "https://example.com/f", client("x" * 1001))


def test_an_empty_title_comes_from_the_page():
    assert read_source("a", "", "https://example.com/a", client(ARTICLE)).title == "Repairs"


@pytest.mark.parametrize("cut", ["Repairs ...", "Rep\u2026", "Study: Repairs ... - Example"])
def test_a_title_that_a_search_engine_cut_is_taken_from_the_page(cut):
    assert read_source("a", cut, "https://example.com/a", client(ARTICLE)).title == "Repairs"


def test_a_cut_title_is_better_than_none():
    page = f"<html><body><article><p>{'Some text. ' * 20}</p></article></body></html>"
    assert read_source("a", "Rep...", "https://example.com/a", client(page)).title == "Rep..."


def test_a_page_without_any_title_is_named_by_its_address():
    s = read_source("a", "", "https://example.com/a", client(PARAGRAPH, kind="text/plain"))
    assert s.title == "example.com/a"


@pytest.mark.parametrize(
    "url", ["https://arxiv.org/abs/2403.1234v2", "http://www.arxiv.org/abs/2403.1234v2"]
)
def test_a_paper_is_read_in_full_but_linked_by_its_summary_page(url):
    asked = []

    def reply(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=make_pdf("The whole paper " * 10))

    s = read_source("a", "A paper", url, open_client(httpx.MockTransport(reply)))
    assert asked == ["https://arxiv.org/pdf/2403.1234v2"]
    assert s.url == url


def test_a_strange_address_is_reported_as_blocked():
    with pytest.raises(SourceBlocked, match="web address"):
        read_source("a", "A", "file:///etc/passwd", client(ARTICLE))


def test_a_paper_without_a_title_is_named_by_its_summary_page():
    def reply(request):
        if "/pdf/" in str(request.url):
            return httpx.Response(200, content=make_pdf("The whole paper " * 10))
        page = "<html><head><title>[2403.1234] Repairs that repeat</title></head></html>"
        return httpx.Response(200, html=page)

    web = open_client(httpx.MockTransport(reply))
    assert (
        read_source("a", "", "https://arxiv.org/abs/2403.1234", web).title == "Repairs that repeat"
    )
