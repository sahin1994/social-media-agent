"""Use the agent from the command line."""

import argparse
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from threading import Timer
from typing import Any

from social_agent import searxng, today
from social_agent.build import Kit, home
from social_agent.graph import Agent, Stopped, Waiting
from social_agent.profile import Profile, ProfileError, load_profile, save_profile
from social_agent.record import STATES, about
from social_agent.review import ReplyError
from social_agent.store import Busy, SavedStep, Store
from social_agent.suggest import Request
from social_agent.writing import MAX_CHARS

PORT = 8060
HELP = """\
  source 3             write claim 3 so that it matches its source
  said 3               write it so that it says only what you said
  view 3 because WHY   write it as your own view. The reason can be left out
  shorter 3            or plainer 3. Without a number: the whole post
  change 3 WORDS       ask for another change. Without a number: of the whole post
  s 3 remove           take the sentence out
  s 3 checked REASON   you checked it yourself. Give a reason or a link
  o 2                  start with opening 2
  e                    edit the text
  c                    check again what could not be checked
  allow NAME           allow a private name in this post
  u                    undo the last change of the text. r makes it again
  versions             all versions of the text. restore 2 goes back to one
  cite end             where the sources stand: end, comment or none
  a                    approve this exact text, with its sources
  q                    leave. Everything is saved"""


def build_agent(folder: Path) -> Agent:
    return Kit(folder).agent(show_progress)


def main(words: Sequence[str] | None = None) -> int:
    chosen = _options().parse_args(words)
    try:
        chosen.run(chosen)
    except (ReplyError, ProfileError, Busy, searxng.SearxngError) as e:
        print(e, file=sys.stderr)
        return 1
    except KeyError as e:
        print(f"There is no run {e.args[0]}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0


def _options() -> argparse.ArgumentParser:
    options = argparse.ArgumentParser(prog="social-agent", description=__doc__)
    commands = options.add_subparsers(required=True, metavar="COMMAND")

    def command(name: str, run: Any, about: str) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=about, description=about)
        added.set_defaults(run=run)
        return added

    new = command("new", _new, "start a post from an idea")
    new.add_argument("idea", nargs="?", default="")
    new.add_argument("--link", action="append", default=[], help="a page to read")
    new.add_argument("--mine", action="append", default=[], help="your own page or repo")
    new.add_argument("--topic", type=int, help="the number of a topic of today")
    find = command("today", _today, "find topics for today")
    find.add_argument("--again", action="store_true", help="look again, although you did today")
    go_on = command("continue", _continue, "carry on, by default with the newest post")
    go_on.add_argument("id", nargs="?")
    command("runs", _runs, "list all posts")
    command("show", _show, "show a post").add_argument("id")
    steps = command("steps", _steps, "show what the agent did")
    steps.add_argument("id")
    steps.add_argument("number", nargs="?", type=int, help="show one step in full")
    command("delete", _delete, "delete a post and all its records").add_argument("id")
    search = command("search", _search, "start or stop the search service (needs Docker)")
    search.add_argument("what", choices=["start", "stop"])
    app = command("app", _app, "open the app in the browser")
    app.add_argument("--port", type=int, default=PORT)
    app.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    command("profile", _profile, "where your rules, posts and private names are kept")
    return options


# Commands


def _today(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
    run_id, is_new = today.begin(agent, chosen.again)
    if is_new:
        try:
            agent.go_on(run_id)
        except (Stopped, KeyboardInterrupt) as e:
            print(str(e) or "Stopped.")
            return
    seen = today.overview(agent)
    for place in seen["search"]["places"]:
        if place["problem"]:
            print(f"Could not read {place['where']}: {place['problem']}")
    if seen["search"]["note"]:
        print(seen["search"]["note"])
    for topic in seen["topics"]:
        if topic["state"] != "new":
            continue
        fits = f", fits {topic['fits']}" if topic["fits"] else ""
        print(f"\n{topic['id']:>4}  {topic['title']}\n      {topic['place']}{fits}")
        if topic["question"]:
            print(f"      {topic['question']}")
        if topic["close_to"]:
            print(f"      You wrote about something close: {topic['close_to'][:70]}")
        print(f"      social-agent new --topic {topic['id']}")


def _new(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
    if chosen.topic is not None:
        run_id = today.start(agent, chosen.topic, chosen.idea)
        try:
            waiting = agent.go_on(run_id)
        except (Stopped, KeyboardInterrupt) as e:
            _say_saved(run_id, e)
            return
        _talk(agent, run_id, waiting)
        return
    for old in today.repeats(agent, chosen.idea):
        begin = old["text"].partition("\n")[0][:70]
        print(f"You wrote about something close{' on ' * bool(old['day'])}{old['day']}: {begin}")
    if not (chosen.link or chosen.mine or searxng.is_running()):
        print("The search service is not running, so only your own words can be used.")
        print("Start it with: social-agent search start   or give pages with --link")
    before = {r.id for r in agent.store.runs()}
    try:
        run_id, waiting = agent.start(chosen.idea, chosen.link, chosen.mine)
    except (Stopped, KeyboardInterrupt) as e:
        new = [r.id for r in agent.store.runs() if r.id not in before]
        _say_saved(new[0] if new else "", e)
        return
    _talk(agent, run_id, waiting)


def _continue(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
    runs = agent.store.runs()
    if not chosen.id and not runs:
        raise ReplyError('There is no post yet. Start one with: social-agent new "your idea"')
    run_id = agent.store.run(chosen.id or runs[0].id).id
    try:
        waiting = agent.go_on(run_id)
    except (Stopped, KeyboardInterrupt) as e:
        _say_saved(run_id, e)
        return
    _talk(agent, run_id, waiting)


def _runs(_: argparse.Namespace) -> None:
    for run in Store(home() / "agent.db").runs():
        day = time.strftime("%Y-%m-%d", time.localtime(run.created))
        print(f"{run.id:>4}  {day}  {run.state:<19}  {run.idea[:70]}")
        if run.note:
            print(f"      {run.note}")


def _show(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
    run = agent.store.run(chosen.id)
    waiting = agent.waiting(run.id)
    if waiting and waiting.kind == "review":
        show_post(waiting.data)
    else:
        print(f"{run.idea}\n{run.state}. {run.note}")


def _steps(chosen: argparse.Namespace) -> None:
    store = Store(home() / "agent.db")
    store.run(chosen.id)
    steps = store.steps(chosen.id)
    if chosen.number is None:
        for step in steps:
            show_progress(step)
        return
    for step in steps:
        if step.number == chosen.number:
            print(json.dumps(step.model_dump(), indent=2, ensure_ascii=False))
            return
    raise ReplyError(f"There is no step {chosen.number}")


def _delete(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
    run = agent.store.run(chosen.id)
    if _ask(f'Delete "{run.idea[:70]}" and all its records? This cannot be undone. [y/N] ') == "y":
        agent.delete(run.id)
        print("Deleted.")


def _search(chosen: argparse.Namespace) -> None:
    if chosen.what == "stop":
        searxng.stop()
        print("The search service was stopped.")
        return
    print("Starting the search service. The first time, Docker downloads it.")
    searxng.start(home())
    print("The search service is running.")


def _app(chosen: argparse.Namespace) -> None:
    import uvicorn  # only needed here, and slow to load

    from social_agent.app import create_app

    address = f"http://127.0.0.1:{chosen.port}"
    with socket.socket() as door:
        door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            door.bind(("127.0.0.1", chosen.port))
        except OSError as e:
            raise ReplyError(f"{address} is already in use. Choose another --port") from e
        app = create_app(Kit(home()), chosen.port)
        print(f"The app runs at {address}. Press Ctrl+C to stop it.", flush=True)
        if not chosen.no_browser:
            Timer(1, webbrowser.open, [address]).start()
        settings = uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=2)
        server = uvicorn.Server(settings)
        app.state.is_closing = lambda: server.should_exit
        server.run(sockets=[door])


def _profile(_: argparse.Namespace) -> None:
    file = home() / "profile.json"
    if not file.exists():
        save_profile(file, Profile())
    profile = load_profile(file)
    print(f"{file}")
    print(
        f"{len(profile.rules)} writing rules, {len(profile.samples)} sample posts, "
        f"{len(profile.never_mention)} private names"
    )


# The talk with the person


def _talk(agent: Agent, run_id: str, waiting: Waiting | None) -> None:
    while waiting:
        if waiting.kind == "answers":
            reply = _answers(agent.store, run_id, waiting.data)
        else:
            show_post(waiting.data)
            reply = _decision(waiting.data)
            if isinstance(reply, Request):
                reply = _suggestion(agent, run_id, reply)
                if not reply:
                    continue
            if reply:  # another window may have changed the post in the meantime
                reply["shown"] = waiting.data["text"]
        if reply is None:
            _say_saved(run_id)
            return
        try:
            waiting = agent.go_on(run_id, reply)
            agent.store.keep_answers(run_id, [])
        except ReplyError as e:
            agent.store.keep_answers(run_id, [])
            waiting = agent.waiting(run_id)
            print(f"\n{e}")
        except (Stopped, KeyboardInterrupt) as e:
            _say_saved(run_id, e)
            return
    print(f"\n{agent.store.run(run_id).note}")


def _answers(store: Store, run_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
    print("\nYour turn. Press Enter to skip a question.")
    questions = data["questions"]
    answers = [*store.kept_answers(run_id), *([""] * len(questions))][: len(questions)]
    for i, question in enumerate(questions):
        if answers[i].strip():
            print(f"\n{question}\n> {answers[i]}")
            continue
        answer = _ask(f"\n{question}\n> ")
        if answer is None:
            return None
        answers[i] = answer
        store.keep_answers(run_id, answers)
    return {"answers": answers}


def _suggestion(agent: Agent, run_id: str, request: Request) -> dict[str, Any] | None:
    """Ask for new versions, and let the person choose. None if theirs stays."""
    try:
        agent.check_suggestion(run_id, request)
        made = agent.suggest(run_id, request)
    except (ReplyError, KeyboardInterrupt) as e:
        print(f"\n{str(e) or 'Stopped.'}")
        return None
    if made.problem:
        print(f"\n{made.problem}")
    choices = [(i, j) for i, c in enumerate(made.changes) for j in range(len(c.versions))]
    if not choices:
        return None
    print("\nYour text stays as it is until you choose.")
    for number, (i, j) in enumerate(choices, 1):
        change, version = made.changes[i], made.changes[i].versions[j]
        if j == 0:
            print(f"\n  Now: {change.old}")
        print(f"  {number}  {STATES[version.state]}: {version.text or '(take it out)'}")
        if version.reason:
            print(f"       {version.reason}")
    several = ", several numbers" if len(made.changes) > 1 else ""
    while True:
        line = _ask(f"\nWhich one? (a number{several}, or Enter to keep yours) > ") or ""
        chosen = line.replace(",", " ").split()
        if not chosen:
            agent.drop(run_id)
            print("Yours stays.")
            return None
        if all(n in map(str, range(1, len(choices) + 1)) for n in chosen):
            break
        print(f"Type a number from 1 to {len(choices)}, or only Enter.")
    picks = [list(choices[int(n) - 1]) for n in dict.fromkeys(chosen)]
    return {"do": "accept", "suggestion": made.id, "picks": picks}


def _asked(how: str, words: list[str], text: str) -> Request:
    """`words` may begin with the number of a sentence."""
    has_number = bool(words) and words[0].isdigit()
    sentences = [int(words[0])] if has_number else []
    rest = " ".join(words[has_number:])
    more = {"why": rest.removeprefix("because ").strip()} if how == "view" else {"ask": rest}
    return Request(how=how, sentences=sentences, text=text, shown=text, **more)


def _show_versions(data: dict[str, Any]) -> None:
    for v in data["versions"]:
        mark = "*" if v["number"] == data["version"] else " "
        at = time.strftime("%H:%M", time.localtime(v["created"]))
        parent = f"from {v['parent']}" if v["parent"] else "      "
        print(f"{mark} {v['number']}  {parent}  {v['what']}  {at}")


def _decision(data: dict[str, Any]) -> dict[str, Any] | Request | None:
    while True:
        line = _ask("\nWhat next? (h for help) > ")
        if line is None:
            return None
        match line.split(maxsplit=3):
            case ["q"]:
                return None
            case ["c"]:
                return {"do": "check_again"}
            case ["source" | "said" | "view" | "shorter" | "plainer" | "change" as how, *_]:
                return _asked("ask" if how == "change" else how, line.split()[1:], data["text"])
            case ["u"]:
                return {"do": "undo"}
            case ["r"]:
                return {"do": "redo"}
            case ["versions"]:
                _show_versions(data)
            case ["restore", number] if number.isdigit():
                return {"do": "restore", "version": int(number)}
            case ["cite", where]:
                return {"do": "cite", "where": where}
            case ["a"]:
                return {"do": "approve"}
            case ["e"]:
                return {"do": "edit", "text": _edit(data["text"])}
            case ["o", number] if number.isdigit():
                return {"do": "open_with", "number": int(number)}
            case ["allow", *_]:
                return {"do": "allow_name", "name": line.removeprefix("allow").strip()}
            case ["s", number, how, *note] if number.isdigit():
                note = " ".join(note)
                return {"do": "settle", "claim": int(number), "how": how, "note": note}
            case _:
                print(HELP)


def _ask(question: str) -> str | None:
    """None if the person wants to leave."""
    try:
        return input(question).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _edit(text: str) -> str:
    # Inside the agent's own folder, which only its owner can open
    with tempfile.TemporaryDirectory(dir=home()) as folder:
        file = Path(folder) / "post.txt"
        file.write_text(text, encoding="utf-8")
        editor = os.environ.get("EDITOR") or "nano"
        try:
            subprocess.run([*shlex.split(editor), str(file)], check=False)
        except (OSError, ValueError):
            print(f"\nThe editor could not be started: {editor}")
        except KeyboardInterrupt:
            return text
        return file.read_text(encoding="utf-8")


def _say_saved(run_id: str, why: BaseException | None = None) -> None:
    if isinstance(why, Stopped):
        print(f"\nStopped: {why}")
    if run_id:
        print(f"\nSaved. Carry on with: social-agent continue {run_id}")


# What is shown


def show_progress(step: SavedStep) -> None:
    seconds = f"{step.ended - step.started:.1f} s" if step.ended else "not finished"
    print(f"{step.number:>4}  {step.name:<18} {about(step, 60):<60} {seconds:>12}", flush=True)
    if step.error:
        print(f"      failed: {step.error}")
    for sent in step.sent:
        print(f"      sent to {sent['site']}: {sent['words']}")


def show_post(data: dict[str, Any]) -> None:
    print(f"\n{'-' * 70}\n{data['text']}\n{'-' * 70}")
    if len(data["text"]) > MAX_CHARS:
        print(f"It has {len(data['text'])} characters. Aim for less than {MAX_CHARS}.")
    if data["sources"]:
        print("Sources:")
        for source in data["sources"]:
            print(f"- {source['title']}: {source['url']}")
    print("\nClaims:")
    for number, claim in enumerate(data["claims"], 1):
        if claim["kind"] != "other":
            _show_claim(number, claim, data["titles"])
    print("\nOther openings:")
    for number, opening in enumerate(data["openings"], 1):
        if opening != data["opening"]:
            print(f"  {number}  {opening}")
    for problem in data["problems"]:
        print(f"\nNote about the draft: {problem}")
    if data["approved"]:
        print("\nApproved. This is the text to copy. Any change needs a new approval.")
        print(f"\n{data['final']}")
        if data["comment"]:
            print(f"\nFor the first comment:\n{data['comment']}")
    else:
        for reason in data["why_not"]:
            print(f"\n{reason}")


def _show_claim(number: int, claim: dict[str, Any], titles: dict[str, str]) -> None:
    settled = {"source": "source's words", "guess": "your view", "checked": "you checked it"}
    result = claim["result"] or "Not checked yet"
    if claim["settled"]:
        result += f" ({settled[claim['settled']]})"
    print(f"  {number}  {result}: {claim['text']}")
    if claim["reason"] and claim["result"] not in ("Supported", "Your words"):
        print(f"       {claim['reason']}")
    if claim["note"]:
        print(f"       {claim['note']}")
    shown = [
        q
        for id in dict.fromkeys(q["source_id"] for q in claim["quotes"])
        for q in [q for q in claim["quotes"] if q["source_id"] == id][:2]
    ]
    for quote in shown:
        page = f", page {quote['page']}" if quote["page"] and quote["source_id"] != "you" else ""
        title = titles.get(quote["source_id"], "What you said")
        print(f'       "{quote["text"]}" ({title}{page})')
    if more := len(claim["quotes"]) - len(shown):
        print(f"       and {more} more, see: social-agent steps")
