"""Open web addresses, but never one that leads into the person's own computer or network."""

import ipaddress
import socket

import httpx

MAX_SECONDS = 20
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; page-reader)"}
_PORTS = {"http": 80, "https": 443}
_REAL_IPV6 = ipaddress.ip_network("2000::/3")  # all that was ever given out


class SourceBlocked(Exception):
    """The source could not be read, so nothing can be said about what it contains."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def open_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    # One dead server address must not use up the whole time: the next address is tried after 4 s
    return httpx.Client(
        headers=_HEADERS,
        follow_redirects=True,
        timeout=httpx.Timeout(MAX_SECONDS, connect=4),
        transport=transport or _OpenWeb(),
    )


def check_address(address: str | httpx.URL) -> httpx.URL:
    try:
        url = httpx.URL(address)
    except httpx.InvalidURL as e:
        raise SourceBlocked("This is not a web address") from e
    names = url.host.rstrip(".").split(".")
    if url.scheme not in _PORTS or not all(0 < len(name) < 64 for name in names):
        raise SourceBlocked("This is not a web address")
    if url.port not in (None, _PORTS[url.scheme]):
        raise SourceBlocked("Only the normal ports of a website are opened")
    return url


class _OpenWeb(httpx.HTTPTransport):
    """Sees every request, also the ones after a redirect.

    It connects to the very address it checked. If the name were looked up again, a site could
    answer with a public address first and a private one the second time.
    """

    def __init__(self) -> None:
        # A kept connection belongs to an address, and two sites can share one
        super().__init__(limits=httpx.Limits(max_keepalive_connections=0))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = check_address(request.url)
        failed: httpx.TransportError | None = None
        for ip in _public_ips(url):
            to_ip = httpx.Request(
                request.method,
                url.copy_with(host=ip),
                headers=request.headers,  # these still hold the site's name
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": url.host},
            )
            try:
                return super().handle_request(to_ip)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                failed = e
        raise failed or httpx.ConnectError("The name has no address")


def _public_ips(url: httpx.URL) -> list[str]:
    try:
        found = socket.getaddrinfo(url.host, _PORTS[url.scheme], type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise httpx.ConnectError("The name was not found") from e
    ips = list(dict.fromkeys(str(entry[4][0]) for entry in found))
    if not all(map(_is_public, ips)):
        raise SourceBlocked("This address is inside your own network")
    return ips


def _is_public(text: str) -> bool:
    ip = ipaddress.ip_address(text.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.version == 6 and ip not in _REAL_IPV6:
        return False  # old and translated forms can hold an address of the home network
    return ip.is_global and not ip.is_multicast
