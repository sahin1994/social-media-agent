import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from helpers import source

from social_agent.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "home" / "agent.db")


def test_a_run_is_kept_when_the_program_starts_again(tmp_path, store):
    run = store.new_run("Agents repeat fixes", ["https://a.com"], ["https://b.com"])
    store.set_state(run.id, "in review", "two claims are open")
    again = Store(tmp_path / "home" / "agent.db").run(run.id)
    assert (again.idea, again.links, again.own_links) == (
        "Agents repeat fixes", ["https://a.com"], ["https://b.com"],
    )  # fmt: skip
    assert (again.state, again.note) == ("in review", "two claims are open")


def test_only_the_owner_can_open_the_folder(tmp_path, store):
    assert stat.S_IMODE((tmp_path / "home").stat().st_mode) == 0o700


def test_an_unknown_run_is_an_error(store):
    with pytest.raises(KeyError):
        store.run("7")


def test_sources_come_back_in_the_order_asked_for(store):
    run = store.new_run("x")
    for name in ("one", "two"):
        store.save_source(run.id, source("Some text.", id=name))
    assert [s.id for s in store.sources(run.id, ["two", "one"])] == ["two", "one"]


def test_an_approval_holds_one_exact_text_and_can_be_cancelled(store):
    run = store.new_run("x")
    store.approve(run.id, "The post")
    assert (store.run(run.id).state, store.run(run.id).approved_text) == ("approved", "The post")
    store.cancel_approval(run.id)
    assert (store.run(run.id).state, store.run(run.id).approved_text) == ("in review", None)


def test_deleting_a_run_removes_everything_it_holds_but_its_searches_still_count(store):
    run, other = store.new_run("x"), store.new_run("y")
    store.save_source(run.id, source("Some text."))
    store.save_source(other.id, source("Some text."))
    store.start_step(run.id, "Search", "plain code", "", None)
    store.save_search(run.id, "secret words", "Google", [], at=100)
    store.delete_run(run.id)
    assert [r.id for r in store.runs()] == [other.id]
    assert store.sources(run.id, ["study"]) == []
    assert store.steps(run.id) == []
    assert store.saved_search("secret words", since=0) is None
    assert store.search_times(since=0) == [100]
    assert store.new_run("z").id not in (run.id, other.id)


def test_several_threads_can_write(store):
    run = store.new_run("x")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: store.save_source(run.id, source("t", id=str(i))), range(40)))
    assert len(store.sources(run.id, map(str, range(40)))) == 40


def test_a_file_from_before_gets_the_new_columns(tmp_path):
    file = tmp_path / "agent.db"
    with closing(sqlite3.connect(file)) as db:
        db.execute(
            "CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, idea TEXT, "
            "links TEXT, own_links TEXT, state TEXT, note TEXT DEFAULT '', approved_text TEXT, "
            "approved_at REAL)"
        )
        db.execute("INSERT INTO runs VALUES (1, 5, 'Old', '[]', '[]', 'approved', '', 'Text', 6)")
        db.commit()
    for _ in range(2):  # the second time there is nothing to add
        [run] = Store(file).runs()
    assert (run.idea, run.approved_text, run.own_idea) == ("Old", "Text", True)
