import httpx
import pytest

from social_agent import web
from social_agent.web import SourceBlocked, open_client

PUBLIC = "93.184.216.34"


@pytest.fixture
def lookup(monkeypatch):
    """The addresses each name leads to. Nothing is really looked up."""
    names = {"example.com": [PUBLIC], "home.example": ["192.168.1.1"]}

    def find(host, port, **_):
        found = names.get(host, [host])
        return [(None, None, None, "", (ip.strip("[]"), port)) for ip in found]

    monkeypatch.setattr(web.socket, "getaddrinfo", find)
    return names


@pytest.fixture
def requests(monkeypatch):
    """What would really be sent, and the replies to give."""
    seen, replies = [], {}

    def send(self, request):
        seen.append(request)
        usual = replies.get(request.headers["host"], httpx.Response(200, text="hello"))
        reply = replies.get(request.url.host, usual)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)
    return seen, replies


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://home.example/",
        "http://example.com:8080/",
        "http://127.0.0.1:11434/",
    ],
)
def test_refuses_addresses_that_are_not_on_the_open_web(url, lookup, requests):
    lookup["localhost"] = ["127.0.0.1"]
    with pytest.raises(SourceBlocked):
        open_client().get(url)
    assert requests[0] == []


def test_refuses_a_name_if_only_one_of_its_addresses_is_private(lookup, requests):
    lookup["mixed.example"] = [PUBLIC, "10.0.0.5"]
    with pytest.raises(SourceBlocked, match="own network"):
        open_client().get("http://mixed.example/")


def test_refuses_a_redirect_into_the_own_network(lookup, requests):
    seen, replies = requests
    replies["example.com"] = httpx.Response(302, headers={"location": "http://192.168.1.1/admin"})
    with pytest.raises(SourceBlocked, match="own network"):
        open_client().get("http://example.com/")
    assert len(seen) == 1


def test_connects_to_the_address_it_checked_and_still_asks_for_the_name(lookup, requests):
    assert open_client().get("https://example.com/a?b=1").text == "hello"
    [sent] = requests[0]
    assert str(sent.url) == f"https://{PUBLIC}/a?b=1"
    assert sent.headers["host"] == "example.com"
    assert sent.extensions["sni_hostname"] == "example.com"  # the certificate must fit the name


def test_tries_the_next_address_when_one_does_not_answer(lookup, requests):
    lookup["example.com"] = ["1.1.1.1", PUBLIC]
    seen, replies = requests
    replies["1.1.1.1"] = httpx.ConnectError("dead")
    assert open_client().get("http://example.com/").text == "hello"
    assert [r.url.host for r in seen] == ["1.1.1.1", PUBLIC]


def test_a_name_that_does_not_exist_is_unreachable(monkeypatch):
    def fail(*_, **__):
        raise OSError("unknown name")

    monkeypatch.setattr(web.socket, "getaddrinfo", fail)
    with pytest.raises(httpx.ConnectError):
        open_client().get("http://no.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a", "example.com", ""])
def test_refuses_other_kinds_of_addresses(url):
    with pytest.raises(SourceBlocked, match="web address"):
        web.check_address(url)
