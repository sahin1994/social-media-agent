import dataclasses

import httpx
import pytest
from helpers import client

from evals import claims as module
from evals.claims import Claim, Label, SourceLink, fingerprint, get_source, problems
from social_agent.sources import read_source

LABELS = [Label.supported] * 20 + [Label.wrong_number] * 10 + [Label.wrong_meaning] * 10
LABELS += [Label.not_in_source] * 10
PAGE = (
    "<html><body><article><p>"
    + "The study followed 1,214 runs. " * 20
    + "</p></article></body></html>"
)


@dataclasses.dataclass
class Set:
    claims: list[Claim]
    labels: dict[str, Label]
    links: dict[str, SourceLink]


@pytest.fixture
def good():
    claims = [Claim(id=f"c{i:02}", text=f"Claim {i}", source_id=f"s{i % 10}") for i in range(50)]
    links = [
        SourceLink(id=f"s{i}", title="T", url="https://x.org", fingerprint="f") for i in range(10)
    ]
    labels = {c.id: label for c, label in zip(claims, LABELS, strict=True)}
    return Set(claims, labels, {s.id: s for s in links})


def found(s: Set) -> list[str]:
    return problems("first", s.claims, s.labels, s.links)


def test_a_good_set_has_no_problems(good):
    assert found(good) == []


def test_a_missing_claim_is_named(good):
    gone = good.claims.pop()
    assert "50 claims needed, found 49" in found(good)
    assert f"{gone.id} has a label but no claim" in found(good)


def test_a_wrong_mix_is_named(good):
    good.labels["c20"] = Label.supported
    assert "10 wrong_number needed, found 9" in found(good)
    assert "20 supported needed, found 21" in found(good)


def test_too_many_claims_from_one_source_are_named(good):
    good.claims[1].source_id = "s0"
    assert "s0 has 6 claims, at most 5 claims from one source" in found(good)


def test_too_few_sources_are_named(good):
    for i in (9, 19, 29, 39, 49):
        good.claims[i].source_id = "s8"
    assert "at least 10 sources needed, found 9" in found(good)


def test_a_repeated_claim_is_named(good):
    good.claims[3].text = "claim  2"
    assert "c03 repeats an earlier claim" in found(good)


def test_an_unknown_source_and_a_missing_label_are_named(good):
    good.claims[0].source_id = "s77"
    del good.labels["c01"]
    assert "c00 has the unknown source s77" in found(good)
    assert "c01 has no label" in found(good)


@pytest.fixture
def link(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "SAVED", tmp_path)
    now = read_source("a", "A", "https://x.org/a", client(PAGE))
    return SourceLink(id="a", title="A", url="https://x.org/a", fingerprint=fingerprint(now))


def test_a_source_is_downloaded_only_once(link):
    def no_internet(request):
        raise httpx.ConnectError("offline", request=request)

    first = get_source(link, client(PAGE))
    offline = httpx.Client(transport=httpx.MockTransport(no_internet))
    assert get_source(link, offline) == first


def test_a_changed_source_is_noticed(link):
    changed = client(PAGE.replace("1,214", "1,300"))
    with pytest.raises(ValueError, match="has changed since the claims were written"):
        get_source(link, changed)
