"""Everything the agent keeps, in one SQLite file on the person's own computer."""

import fcntl
import json
import os
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from pydantic import BaseModel

from social_agent.model import ModelCall
from social_agent.sources import Source

State = Literal[
    "researching",
    "waiting for answers",
    "writing",
    "in review",
    "approved",
    "published",
    "failed",
    "done",  # a search for topics
]
_TABLES = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, idea TEXT, links TEXT, own_links TEXT,
    state TEXT, note TEXT DEFAULT '', approved_text TEXT, approved_at REAL);
CREATE TABLE IF NOT EXISTS steps (
    run_id INTEGER, number INTEGER, name TEXT, kind TEXT, why TEXT, input TEXT,
    output TEXT DEFAULT 'null', calls TEXT DEFAULT '[]', sent TEXT DEFAULT '[]',
    error TEXT DEFAULT '', started REAL, ended REAL, PRIMARY KEY (run_id, number));
CREATE TABLE IF NOT EXISTS sources (run_id INTEGER, id TEXT, source TEXT, PRIMARY KEY (run_id, id));
CREATE TABLE IF NOT EXISTS searches (
    at REAL, run_id INTEGER, query TEXT, engine TEXT, results TEXT);
CREATE TABLE IF NOT EXISTS answers (run_id INTEGER PRIMARY KEY, answers TEXT);
CREATE TABLE IF NOT EXISTS versions (
    run_id INTEGER, number INTEGER, parent INTEGER, what TEXT, created REAL, post TEXT,
    PRIMARY KEY (run_id, number));
CREATE TABLE IF NOT EXISTS suggestions (run_id INTEGER PRIMARY KEY, at REAL, suggestion TEXT);
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, shown REAL, kind TEXT, url TEXT,
    topic TEXT, state TEXT DEFAULT 'new', post_id INTEGER);
CREATE INDEX IF NOT EXISTS searches_at ON searches (at);
"""
TOPIC_DAYS = 90  # so long it is remembered that a topic was shown
_NEW_COLUMNS = {  # of runs. A file from before gets them when it is opened
    "kind": "TEXT DEFAULT 'post'",
    "own_idea": "INTEGER DEFAULT 1",
}


class Busy(Exception):
    """Another window or program is working on this run."""


class NoRun(KeyError):
    def __str__(self) -> str:
        return f"There is no post {self.args[0]}"


class Run(BaseModel):
    id: str
    created: float
    kind: Literal["post", "topics"] = "post"
    idea: str
    own_idea: bool = True  # the person's own words, and not a headline
    links: list[str]
    own_links: list[str]
    state: State
    note: str
    approved_text: str | None


class Version(BaseModel):
    """The text of a post at one time. `parent` is the version it was made from, or 0."""

    number: int
    parent: int
    what: str
    created: float


class SavedStep(BaseModel):
    number: int
    name: str
    kind: str
    why: str
    input: Any
    output: Any
    calls: list[ModelCall]
    sent: list[dict[str, str]]
    error: str
    started: float
    ended: float | None  # None while it runs, or if the program was stopped in it


class SavedTopic(BaseModel):
    id: int
    run_id: str
    shown: float
    topic: dict[str, Any]
    state: Literal["new", "written", "turned down"]
    post_id: str | None


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.chmod(0o600)  # the files SQLite puts next to it get the same rights
        self.path = path
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA secure_delete=ON")  # deleted text is overwritten in the file
        self._db.executescript(_TABLES)
        there = {row["name"] for row in self._db.execute("PRAGMA table_info(runs)")}
        for name, kind in _NEW_COLUMNS.items():
            if name not in there:
                with suppress(sqlite3.OperationalError):  # another window was faster
                    self._db.execute(f"ALTER TABLE runs ADD COLUMN {name} {kind}")

    def _do(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    def close(self) -> None:
        self._db.close()

    # One place at a time

    @contextmanager
    def hold(self, id: str) -> Iterator[None]:
        """Only one window or program can work on a run. The lock ends with the program."""
        file = self._lock_file(id)
        try:
            for wait in (0.05, 0.1, 0.2, 0):  # `is_held` takes it for a moment
                try:
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if not wait:
                        raise Busy("The agent is working on this post now") from None
                    time.sleep(wait)
            yield
        finally:
            os.close(file)

    def is_held(self, id: str) -> bool:
        file = self._lock_file(id)
        try:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        finally:
            os.close(file)
        return False

    def _lock_file(self, id: str) -> int:
        folder = self.path.parent / "locks"
        folder.mkdir(mode=0o700, exist_ok=True)
        return os.open(folder / str(int(id)), os.O_RDWR | os.O_CREAT, 0o600)

    # Runs

    def new_run(
        self,
        idea: str,
        links: Iterable[str] = (),
        own_links: Iterable[str] = (),
        own_idea: bool = True,
        kind: Literal["post", "topics"] = "post",
    ) -> Run:
        [row] = self._do(
            "INSERT INTO runs (created, idea, links, own_links, own_idea, kind, state) "
            "VALUES (?, ?, ?, ?, ?, ?, 'researching') RETURNING *",
            time.time(), idea, json.dumps(list(links)), json.dumps(list(own_links)), own_idea, kind,
        )  # fmt: skip
        return _run(row)

    def run(self, id: str) -> Run:
        rows = self._do("SELECT * FROM runs WHERE id = ?", id)
        if not rows:
            raise NoRun(id)
        return _run(rows[0])

    def runs(self, kind: str = "post") -> list[Run]:
        """The newest first."""
        found = self._do("SELECT * FROM runs WHERE kind = ? ORDER BY id DESC", kind)
        return [_run(row) for row in found]

    def set_idea(self, id: str, idea: str) -> None:
        self._do("UPDATE runs SET idea = ? WHERE id = ?", idea, id)

    def add_links(self, id: str, links: Iterable[str]) -> None:
        known = self.run(id).links
        self._do("UPDATE runs SET links = ? WHERE id = ?", json.dumps([*known, *links]), id)

    def set_state(self, id: str, state: State, note: str = "") -> None:
        self._do("UPDATE runs SET state = ?, note = ? WHERE id = ?", state, note, id)

    def approve(self, id: str, text: str) -> None:
        self._do(
            "UPDATE runs SET state = 'approved', note = '', approved_text = ?, approved_at = ? "
            "WHERE id = ?", text, time.time(), id,
        )  # fmt: skip

    def cancel_approval(self, id: str) -> None:
        self._do(
            "UPDATE runs SET state = 'in review', approved_text = NULL, approved_at = NULL "
            "WHERE id = ?", id,
        )  # fmt: skip

    def keep_answers(self, id: str, answers: list[str]) -> None:
        """Answers given so far, before the last question is answered."""
        self._do("REPLACE INTO answers VALUES (?, ?)", id, json.dumps(answers))

    def kept_answers(self, id: str) -> list[str]:
        rows = self._do("SELECT answers FROM answers WHERE run_id = ?", id)
        return json.loads(rows[0]["answers"]) if rows else []

    def delete_run(self, id: str) -> None:
        self._do("DELETE FROM runs WHERE id = ?", id)
        for table in ("steps", "sources", "answers", "versions", "suggestions"):
            self._do(f"DELETE FROM {table} WHERE run_id = ?", id)
        self._do("UPDATE topics SET post_id = NULL WHERE post_id = ?", id)
        # The time stays, because the search engines still count it
        self._do("UPDATE searches SET query = '', results = '[]' WHERE run_id = ?", id)
        self._do("PRAGMA wal_checkpoint(TRUNCATE)")
        (self.path.parent / "locks" / str(int(id))).unlink(missing_ok=True)

    def approved(self) -> list[tuple[str, str, float]]:
        """The run, the text and the time of every approved post."""
        rows = self._do("SELECT id, approved_text, approved_at FROM runs WHERE approved_at > 0")
        return [(str(row["id"]), row["approved_text"], row["approved_at"]) for row in rows]

    # Topics

    def keep_topics(self, run_id: str, topics: Iterable[Any]) -> None:
        now = time.time()
        for t in topics:
            self._do(
                "INSERT INTO topics (run_id, shown, kind, url, topic) VALUES (?, ?, ?, ?, ?)",
                run_id, now, t.kind, t.url, _json(t),
            )  # fmt: skip
        self._do("DELETE FROM topics WHERE shown < ?", now - TOPIC_DAYS * 24 * 3600)

    def topics(self, since: float = 0) -> list[SavedTopic]:
        """Those of the newest search first."""
        rows = self._do("SELECT * FROM topics WHERE shown > ? ORDER BY run_id DESC, id", since)
        return [_topic(row) for row in rows]

    def topic(self, id: int) -> SavedTopic:
        rows = self._do("SELECT * FROM topics WHERE id = ?", id) if abs(id) < 2**63 else []
        if not rows:
            raise NoRun(f"from topic {id}")
        return _topic(rows[0])

    def topic_of(self, run_id: str) -> SavedTopic | None:
        """The topic a post was started from."""
        rows = self._do("SELECT * FROM topics WHERE post_id = ?", run_id)
        return _topic(rows[0]) if rows else None

    def mark_topic(self, id: int, state: str, post_id: str | None = None) -> None:
        self._do("UPDATE topics SET state = ?, post_id = ? WHERE id = ?", state, post_id, id)

    # Versions of a post

    def keep_version(self, id: str, number: int, parent: int, what: str, post: dict) -> None:
        """If the version is there already, only its results are new."""
        self._do(
            "INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT DO UPDATE SET post = excluded.post",
            id, number, parent, what, time.time(), _json(post),
        )  # fmt: skip

    def versions(self, id: str) -> list[Version]:
        rows = self._do(
            "SELECT number, parent, what, created FROM versions WHERE run_id = ? ORDER BY number",
            id,
        )
        return [Version(**dict(row)) for row in rows]

    def version(self, id: str, number: int) -> dict[str, Any]:
        """The whole post as it was."""
        rows = []
        if abs(number) < 2**63:  # the largest number SQLite knows
            rows = self._do("SELECT post FROM versions WHERE run_id = ? AND number = ?", id, number)
        if not rows:
            raise NoRun(f"{id}, version {number}")
        return json.loads(rows[0]["post"])

    # The newest suggestion for a post

    def keep_suggestion(self, id: str, suggestion: Any) -> None:
        """None takes it away."""
        if suggestion is None:
            self._do("DELETE FROM suggestions WHERE run_id = ?", id)
            return
        self._do("REPLACE INTO suggestions VALUES (?, ?, ?)", id, time.time(), _json(suggestion))

    def suggestion(self, id: str) -> dict[str, Any] | None:
        rows = self._do("SELECT suggestion FROM suggestions WHERE run_id = ?", id)
        return json.loads(rows[0]["suggestion"]) if rows else None

    # Steps

    def start_step(self, run_id: str, name: str, kind: str, why: str, input: Any) -> int:
        [row] = self._do(
            "INSERT INTO steps (run_id, number, name, kind, why, input, started) SELECT "
            "?1, COALESCE(MAX(number), 0) + 1, ?2, ?3, ?4, ?5, ?6 FROM steps WHERE run_id = ?1 "
            "RETURNING number", run_id, name, kind, why, _json(input), time.time(),
        )  # fmt: skip
        return row["number"]

    def end_step(
        self, run_id: str, number: int, output: Any, calls: list[ModelCall],
        sent: list[dict[str, str]], error: str,
    ) -> SavedStep:  # fmt: skip
        [row] = self._do(
            "UPDATE steps SET output = ?, calls = ?, sent = ?, error = ?, ended = ? "
            "WHERE run_id = ? AND number = ? RETURNING *",
            _json(output), _json(calls), _json(sent), error, time.time(), run_id, number,
        )  # fmt: skip
        return _step(row)

    def steps(self, run_id: str) -> list[SavedStep]:
        rows = self._do("SELECT * FROM steps WHERE run_id = ? ORDER BY number", run_id)
        return [_step(row) for row in rows]

    def outputs(self, run_id: str, name: str) -> list[Any]:
        """What the steps with this name gave."""
        rows = self._do(
            "SELECT output FROM steps WHERE run_id = ? AND name = ? AND output IS NOT NULL",
            run_id, name,
        )  # fmt: skip
        return [json.loads(row["output"]) for row in rows]

    def last_change(self, run_id: str) -> str:
        """Another text whenever a step, the state or the suggestion changed."""
        [row] = self._do(
            "SELECT (SELECT state || note FROM runs WHERE id = ?1) || ' ' || COUNT(*) || ' ' "
            "|| COUNT(ended) || ' ' || COALESCE("
            "(SELECT at FROM suggestions WHERE run_id = ?1), '') AS seen "
            "FROM steps WHERE run_id = ?1", run_id,
        )  # fmt: skip
        return row["seen"] or ""

    # Sources

    def save_source(self, run_id: str, source: Source) -> None:
        self._do(
            "INSERT OR REPLACE INTO sources VALUES (?, ?, ?)",
            run_id, source.id, source.model_dump_json(),
        )  # fmt: skip

    def sources(self, run_id: str, ids: Iterable[str]) -> list[Source]:
        rows = [
            row
            for id in ids
            for row in self._do(
                "SELECT source FROM sources WHERE run_id = ? AND id = ?", run_id, id
            )
        ]
        return [Source.model_validate_json(row["source"]) for row in rows]

    # Searches

    def save_search(
        self, run_id: str, query: str, engine: str, results: list[dict], at: float
    ) -> None:
        self._do(
            "INSERT INTO searches VALUES (?, ?, ?, ?, ?)",
            at, run_id, query, engine, json.dumps(results),
        )  # fmt: skip

    def saved_search(self, query: str, since: float) -> tuple[str, list[dict]] | None:
        """The engine that answered and its results. Refused searches have no engine."""
        rows = self._do(
            "SELECT engine, results FROM searches WHERE query = ? AND at > ? AND engine != '' "
            "ORDER BY at DESC LIMIT 1", query, since,
        )  # fmt: skip
        return (rows[0]["engine"], json.loads(rows[0]["results"])) if rows else None

    def search_times(self, since: float, run_id: str | None = None) -> list[float]:
        rows = self._do(
            "SELECT at FROM searches WHERE at > ?1 AND (?2 IS NULL OR run_id = ?2) ORDER BY at",
            since, run_id,
        )  # fmt: skip
        return [row["at"] for row in rows]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=lambda o: o.model_dump(mode="json"))


def _run(row: sqlite3.Row) -> Run:
    lists = {key: json.loads(row[key]) for key in ("links", "own_links")}
    return Run(**{**dict(row), "id": str(row["id"]), **lists})


def _topic(row: sqlite3.Row) -> SavedTopic:
    ids = {key: str(row[key]) if row[key] else None for key in ("run_id", "post_id")}
    return SavedTopic(**{**dict(row), **ids, "topic": json.loads(row["topic"])})


def _step(row: sqlite3.Row) -> SavedStep:
    lists = {key: json.loads(row[key]) for key in ("input", "output", "calls", "sent")}
    return SavedStep(**{**dict(row), **lists})
