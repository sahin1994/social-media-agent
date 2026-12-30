import threading

import httpx
import pytest
from helpers import source

from evals.claims import Claim, Label
from evals.mark import MarkStore, make_server

CLAIMS = [
    Claim(id=f"c0{i}", text=f"The study followed {i}00 runs", source_id="study") for i in (1, 2, 3)
]
STUDY = source(
    "Nothing here.",
    "The study followed 300 runs in four projects.",
    full_text="Menu: more about how the study followed 300 runs",
)


def test_marks_are_kept_after_closing(tmp_path):
    MarkStore(tmp_path / "m.json").save("c01", Label.supported, 40)
    again = MarkStore(tmp_path / "m.json")
    assert again.marks() == {"c01": Label.supported}
    assert again.next_unmarked(CLAIMS).id == "c02"


def test_a_mark_can_be_changed_or_cleared(tmp_path):
    store = MarkStore(tmp_path / "m.json")
    store.save("c01", Label.supported, 40)
    store.save("c01", Label.wrong_number, 5)
    assert store.marks() == {"c01": Label.wrong_number}
    store.save("c01", None, 1)
    assert store.marks() == {}


def test_a_skipped_claim_comes_back_last(tmp_path):
    store = MarkStore(tmp_path / "m.json")
    store.save("c02", Label.supported, 1)
    assert store.next_unmarked(CLAIMS, after="c02").id == "c03"
    store.save("c03", Label.supported, 1)
    assert store.next_unmarked(CLAIMS, after="c03").id == "c01"


def test_nothing_is_left_when_all_are_marked(tmp_path):
    store = MarkStore(tmp_path / "m.json")
    for c in CLAIMS:
        store.save(c.id, Label.supported, 1)
    assert store.next_unmarked(CLAIMS) is None


@pytest.fixture
def web(tmp_path):
    store = MarkStore(tmp_path / "m.json")
    server = make_server(CLAIMS, store, lambda source_id: STUDY, port=0)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}") as client:
        client.store = store
        yield client
    server.shutdown()
    server.server_close()


def test_a_claim_comes_with_its_source_and_closest_passages(web):
    c = web.get("/claim/c03").json()
    assert c["text"] == "The study followed 300 runs"
    assert c["source"] == {"title": "study", "url": "https://example.com/study"}
    assert c["passages"] == [{"page": 2, "text": "The study followed 300 runs in four projects."}]


def test_the_page_never_gives_away_the_answer(web):
    for path in ("/", "/state", "/claim/c01"):
        assert "expected" not in web.get(path).text


def test_marking_saves_and_names_the_next_claim(web):
    reply = web.post("/mark", json={"id": "c01", "label": "supported", "seconds": 3})
    assert reply.json() == {"marks": {"c01": "supported"}, "next": "c02"}
    assert web.store.marks() == {"c01": Label.supported}


def test_the_whole_source_can_be_searched(web):
    found = web.get("/search/c01", params={"q": "menu projects"}).json()
    assert {p["page"] for p in found} == {2, None}


@pytest.mark.parametrize("path", ["/claim/c99", "/nothing", "/search/c99"])
def test_unknown_pages_are_not_found(web, path):
    assert web.get(path).status_code == 404


@pytest.mark.parametrize("body", [{"id": "c99", "label": "supported"}, {"id": "c01", "label": "x"}])
def test_a_wrong_mark_is_refused(web, body):
    assert web.post("/mark", json=body).status_code == 400
    assert web.store.marks() == {}


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {"host": "evil.example"}])
def test_requests_from_other_websites_are_refused(web, headers):
    body = {"id": "c01", "label": "supported"}
    assert web.post("/mark", json=body, headers=headers).status_code == 403
    assert web.store.marks() == {}
