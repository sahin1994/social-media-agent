"""A page for marking claims by hand. Every mark is saved at once, so you can stop at any time.

Start it with: uv run python -m evals.mark first
"""

import json
import sys
import threading
import webbrowser
from collections.abc import Callable
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from evals.claims import FOLDER, Claim, Label, get_source, load_claims, load_links
from social_agent.passages import Passage, find_passages, split_source
from social_agent.sources import Source

PAGE = Path(__file__).with_name("mark.html")


class MarkStore:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        self._saved = json.loads(path.read_text()) if path.exists() else {}

    def save(self, claim_id: str, label: Label | None, seconds: float) -> None:
        with self._lock:
            if label is None:
                self._saved.pop(claim_id, None)
            else:
                self._saved[claim_id] = {"label": label, "seconds": round(seconds)}
            # Written beside the file and then swapped, so a crash cannot leave half a file
            new = self._path.with_suffix(".new")
            new.write_text(json.dumps(dict(sorted(self._saved.items())), indent=1) + "\n")
            new.replace(self._path)

    def marks(self) -> dict[str, Label]:
        return {claim_id: Label(m["label"]) for claim_id, m in self._saved.items()}

    def next_unmarked(self, claims: list[Claim], after: str = "") -> Claim | None:
        """The next one after `after`. Skipped claims come back at the end."""
        start = next((i for i, c in enumerate(claims, 1) if c.id == after), 0)
        return next((c for c in claims[start:] + claims[:start] if c.id not in self._saved), None)


def make_server(
    claims: list[Claim], store: MarkStore, find_source: Callable[[str], Source], port: int = 8060
) -> ThreadingHTTPServer:
    by_id = {c.id: c for c in claims}

    @lru_cache
    def read(source_id: str) -> tuple[Source, list[Passage], list[Passage]]:
        """The source, the passages of the article, and those from the rest of the page."""
        source = find_source(source_id)
        return source, split_source(source), split_source(source, full=True)

    def closest(words: str, passages: list[Passage], limit: int) -> list[dict]:
        found = find_passages(words, passages, limit)
        return [{"page": p.page, "text": p.text} for p in found]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not self._from_this_computer():
                return self._send(403, "Refused")
            url = urlsplit(self.path)
            kind, _, claim_id = unquote(url.path).strip("/").partition("/")
            claim = by_id.get(claim_id)
            if not kind:
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if kind == "state":
                return self._send(200, {"ids": list(by_id), **self._progress()})
            if kind == "claim" and claim:
                source, article, _ = read(claim.source_id)
                return self._send(
                    200,
                    {
                        "id": claim.id,
                        "text": claim.text,
                        "source": {"title": source.title, "url": source.url},
                        "passages": closest(claim.text, article, 3),
                    },
                )
            if kind == "search" and claim:
                words = parse_qs(url.query).get("q", [""])[0]
                _, article, rest = read(claim.source_id)
                return self._send(200, closest(words, article + rest, 8))
            return self._send(404, "Not found")

        def do_POST(self):
            if not self._from_this_computer():
                return self._send(403, "Refused")
            try:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                label = Label(body["label"]) if body["label"] else None
                claim_id = by_id[body["id"]].id
                seconds = float(body.get("seconds", 0))
            except (KeyError, TypeError, ValueError):
                return self._send(400, "Unknown claim or answer")
            store.save(claim_id, label, seconds)
            return self._send(200, self._progress(after=claim_id))

        def _progress(self, after: str = "") -> dict:
            following = store.next_unmarked(claims, after)
            return {"marks": store.marks(), "next": following.id if following else None}

        def _from_this_computer(self) -> bool:
            here = {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}
            origin = self.headers.get("origin")
            return self.headers.get("host") in here and (
                origin is None or origin.removeprefix("http://") in here
            )

        def _send(self, status: int, body, kind: str = "application/json") -> None:
            content = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args) -> None:
            pass  # one line per click is only noise

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(set_name: str) -> None:
    links = load_links()
    store = MarkStore(FOLDER / f"{set_name}-marks.json")
    server = make_server(load_claims(set_name), store, lambda i: get_source(links[i]))
    address = f"http://127.0.0.1:{server.server_port}"
    print(f"Open {address} to mark the claims. Press Ctrl+C here when you are done.")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\n{len(store.marks())} claims are marked.")


if __name__ == "__main__":
    main(*sys.argv[1:])
