"""Small stand-ins for web pages and PDFs, so tests need no internet."""

import httpx

from social_agent.sources import Page, Source
from social_agent.web import open_client


def make_pdf(*pages: str) -> bytes:
    """The smallest PDF that holds one text per page."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        f"<</Type/Pages/Kids[{kids}]/Count {len(pages)}>>",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    for i, text in enumerate(pages):
        draw = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET" if text else ""
        objects.append(
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 900 800]/Contents {5 + 2 * i} 0 R"
            "/Resources<</Font<</F1 3 0 R>>>>>>"
        )
        objects.append(f"<</Length {len(draw)}>>\nstream\n{draw}\nendstream")
    body = "".join(f"{n} 0 obj\n{o}\nendobj\n" for n, o in enumerate(objects, 1))
    return f"%PDF-1.4\n{body}trailer\n<</Root 1 0 R>>\n%%EOF".encode()


def client(content: str | bytes = "", status: int = 200, kind: str = "text/html") -> httpx.Client:
    """A web client that always gets the same reply."""

    def reply(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=content, headers={"content-type": kind})

    return open_client(httpx.MockTransport(reply))


def source(*texts: str, id: str = "study", full_text: str = "", paged: bool = True) -> Source:
    pages = [Page(number=i if paged else None, text=t) for i, t in enumerate(texts, 1)]
    return Source(
        id=id, title=id, url=f"https://example.com/{id}", pages=pages, full_text=full_text
    )


class Scripted:
    """A model that gives prepared answers, one after the other for each kind of answer."""

    name = "scripted"

    def __init__(self, *answers):
        self.left, self.prompts = list(answers), []

    def ask(self, prompt, answer):
        self.prompts.append(prompt)
        for i, reply in enumerate(self.left):
            if isinstance(reply, Exception):
                raise self.left.pop(i)
            if isinstance(reply, answer):
                return self.left.pop(i)
        raise AssertionError(f"No answer of the kind {answer.__name__} is left")
