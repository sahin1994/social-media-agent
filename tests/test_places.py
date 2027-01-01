"""Reading feeds, lists of papers, repos and folders."""

import json
import os
import time
from datetime import UTC, datetime
from email.utils import format_datetime

import httpx
import pytest

from social_agent.feeds import plain_text
from social_agent.places import read_place
from social_agent.profile import Place
from social_agent.web import SourceBlocked, open_client

NOW = datetime(2026, 12, 31, 12, tzinfo=UTC).timestamp()
DAY = 24 * 3600


def rfc(days_ago):
    return format_datetime(datetime.fromtimestamp(NOW - days_ago * DAY, UTC))


def iso(days_ago):
    return datetime.fromtimestamp(NOW - days_ago * DAY, UTC).isoformat()


def read(place, pages, sent=None):
    """`pages` holds what stands at each address."""

    def reply(request):
        found = pages.get(str(request.url))
        if found is None:
            return httpx.Response(404)
        kind = "text/html" if "<html" in str(found) else "application/xml"
        return httpx.Response(200, content=found, headers={"content-type": kind})

    told = [] if sent is None else sent
    client = open_client(httpx.MockTransport(reply))
    return read_place(place, client, lambda site, words: told.append((site, words)), NOW)


NEWS = Place(kind="news", where="https://blog.example.com/feed")
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>A blog</title>
<item><title>Agents &amp;amp; tools</title><link>/agents</link><pubDate>{rfc(1)}</pubDate>
<description>&lt;p&gt;They &lt;b&gt;fail&lt;/b&gt; often.&lt;/p&gt;</description></item>
<item><title>Old</title><link>https://blog.example.com/old</link><pubDate>{rfc(20)}</pubDate></item>
<item><title>No date</title><link>https://blog.example.com/none</link></item>
<item><title>Tomorrow's news</title><link>https://blog.example.com/f</link>
<pubDate>{rfc(-9)}</pubDate></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item>
<item><title></title><link>https://blog.example.com/empty</link></item>
</channel></rss>"""


def test_reads_a_news_feed():
    sent = []
    first, *others = read(NEWS, {NEWS.where: RSS}, sent)
    assert (first.title, first.url) == ("Agents & tools", "https://blog.example.com/agents")
    assert (first.text, first.place, first.kind) == ("They fail often.", "blog.example.com", "news")
    assert first.at == pytest.approx(NOW - DAY)
    # A date in the future is as good as none, and what has no date comes last
    assert [(i.title, i.at) for i in others] == [("No date", None), ("Tomorrow's news", None)]
    assert sent == [("blog.example.com", NEWS.where)]


def test_reads_atom_and_the_old_form():
    atom = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title type="html">One</title>
    <link rel="self" href="https://blog.example.com/self"/><link href="https://blog.example.com/1"/>
    <updated>{iso(2)}</updated><summary>Short.</summary></entry></feed>"""
    [item] = read(NEWS, {NEWS.where: atom})
    assert (item.title, item.url, item.text) == ("One", "https://blog.example.com/1", "Short.")
    old = f"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"><item>
    <title>Two</title><link>https://blog.example.com/2</link><dc:date>{iso(3)}</dc:date></item>
    </rdf:RDF>"""
    assert [i.title for i in read(NEWS, {NEWS.where: old})] == ["Two"]


def test_follows_a_normal_page_to_its_feed():
    page = """<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml">
    </head><body>Hello</body></html>"""
    place = Place(kind="news", where="https://blog.example.com/")
    pages = {place.where: page, "https://blog.example.com/feed.xml": RSS}
    assert len(read(place, pages)) == 3


@pytest.mark.parametrize(
    "content",
    [
        "", "not a feed", "<html><body>Just a page</body></html>", "<rss><channel><item><title>",
        # It names itself as its feed
        '<html><head><link rel="alternate" type="application/rss+xml" href="/feed"></head></html>',
    ],
)  # fmt: skip
def test_says_when_there_is_no_feed(content):
    with pytest.raises(SourceBlocked, match="feed"):
        read(NEWS, {NEWS.where: content})


def test_a_feed_that_wants_to_fill_the_memory_or_read_files_gets_nothing():
    names = "".join(f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 10))
    bomb = f"""<!DOCTYPE rss [<!ENTITY a0 "ha"><!ENTITY f SYSTEM "file:///etc/passwd">{names}]>
    <rss><channel><item><title>Ha &a9; &f;</title><link>https://blog.example.com/b</link></item>
    </channel></rss>"""
    started = time.monotonic()
    try:
        found = read(NEWS, {NEWS.where: bomb})
    except SourceBlocked:
        found = []
    assert time.monotonic() - started < 1
    assert all(len(i.title) < 100 and "root" not in i.title for i in found)


def test_reads_the_new_papers_of_an_arxiv_subject():
    def paper(title, kind):
        return f"""<item><title>{title}</title><link>https://arxiv.org/abs/2612.1</link>
        <description>arXiv:2612.1v1 Announce Type: {kind} \nAbstract: We test agents.</description>
        <arxiv:announce_type>{kind}</arxiv:announce_type><pubDate>{rfc(0)}</pubDate></item>"""

    feed = f"""<rss xmlns:arxiv="http://arxiv.org/schemas/atom" version="2.0"><channel>
    {paper("New one", "new")}{paper("An old one again", "replace")}</channel></rss>"""
    [item] = read(Place(kind="papers", where="cs.AI"), {"https://rss.arxiv.org/rss/cs.AI": feed})
    assert (item.title, item.text, item.place) == ("New one", "We test agents.", "arXiv cs.AI")


def test_an_arxiv_feed_without_papers_is_no_error():
    empty = '<rss version="2.0"><channel><title>cs.AI updates</title></channel></rss>'
    assert (
        read(Place(kind="papers", where="cs.AI"), {"https://rss.arxiv.org/rss/cs.AI": empty}) == []
    )


def test_reads_the_daily_list_of_papers():
    def entry(id, title):
        about = {"id": id, "title": title, "summary": "We\ntest.", "publishedAt": iso(2)}
        return {"paper": {**about, "submittedOnDailyAt": iso(0)}}

    data = [entry("2612.47935", "A paper"), entry("../x", "Bad"), {"paper": None}, "x"]
    address = "https://huggingface.co/api/daily_papers?limit=100"
    place = Place(kind="papers", where="daily")
    [item] = read(place, {address: json.dumps(data)})
    assert (item.url, item.text) == ("https://arxiv.org/abs/2612.47935", "We test.")
    assert item.place == "Hugging Face daily papers"
    with pytest.raises(SourceBlocked, match="list"):
        read(place, {address: "{}"})


def test_a_repo_is_one_item_with_its_last_changes():
    def change(title, days_ago):
        return f"<entry><title>\n  {title}\n</title><updated>{iso(days_ago)}</updated></entry>"

    titles = [
        "feat(judge): Ask once more (#12…",
        "Merge branch main",
        "chore(deps): bump x",
        "Check numbers",
    ]
    feed = "".join(change(t, i) for i, t in enumerate(titles)) + change("Long ago", 30)
    place = Place(kind="repo", where="me/judge")
    atom = f'<feed xmlns="http://www.w3.org/2005/Atom">{feed}</feed>'
    [item] = read(place, {"https://github.com/me/judge/commits.atom": atom})
    assert (item.title, item.url) == ("What changed in judge", "https://github.com/me/judge")
    assert item.text == "Ask once more. Check numbers"
    with pytest.raises(SourceBlocked, match="private"):
        read(place, {})


def test_reads_the_notes_of_a_folder_and_nothing_else(tmp_path):
    folder = tmp_path / "notes"
    (folder / "sub").mkdir(parents=True)
    (folder / ".hidden").mkdir()
    (tmp_path / "secret.md").write_text("# Secret")
    for name, text in {
        "a.md": "---\ntags: x\n---\n\n# Agents repeat fixes\n\nI saw it *twice*.",
        "sub/b.txt": "A first line\nand more", "c.py": "print()", ".d.md": "hidden",
        ".hidden/e.md": "hidden", "empty.md": " ", "old.md": "# Old",
    }.items():  # fmt: skip
        (folder / name).write_text(text)
        os.utime(folder / name, (NOW - DAY, NOW - DAY))
    os.utime(folder / "old.md", (NOW - 20 * DAY, NOW - 20 * DAY))
    (folder / "link.md").symlink_to(tmp_path / "secret.md")
    sent = []
    found = read(Place(kind="folder", where=str(folder)), {}, sent)
    assert sorted((i.title, i.text) for i in found) == [
        ("A first line", "and more"), ("Agents repeat fixes", "I saw it twice."),
    ]  # fmt: skip
    assert all(i.url.startswith("file:///") and i.place == "notes" for i in found)
    assert sent == []


def test_a_folder_that_is_gone_is_named(tmp_path):
    with pytest.raises(SourceBlocked, match="not there"):
        read(Place(kind="folder", where=str(tmp_path / "gone")), {})


@pytest.mark.parametrize("text", ["<a", "<!--", "</p", "<p <"])
def test_a_feed_of_broken_signs_takes_no_time(text):
    started = time.monotonic()
    plain_text(text * 100_000)
    assert time.monotonic() - started < 2


def test_signs_with_a_name_do_not_cut_a_title():
    item = "<item><title>Caf&eacute;&nbsp;agents &amp; tools</title><link>/x</link></item>"
    [found] = read(NEWS, {NEWS.where: f"<rss><channel>{item}</channel></rss>"})
    assert found.title == "Caf\u00e9 agents & tools"


def test_a_folder_that_may_not_be_read_is_no_empty_folder(tmp_path):
    (tmp_path / "a.md").write_text("# A note")
    try:
        tmp_path.chmod(0o000)
        with pytest.raises(SourceBlocked, match="may not be read"):
            read(Place(kind="folder", where=str(tmp_path)), {})
        tmp_path.chmod(0o444)  # the names can be read, and the files cannot
        with pytest.raises(SourceBlocked, match="may not be read"):
            read(Place(kind="folder", where=str(tmp_path)), {})
    finally:
        tmp_path.chmod(0o700)
