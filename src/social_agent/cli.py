"""Use the agent from the command line."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from social_agent import searxng
from social_agent.graph import Agent, Stopped, Waiting
from social_agent.model import OllamaModel
from social_agent.profile import Profile, ProfileError, load_profile
from social_agent.review import ReplyError
from social_agent.search import Search, SearxngEngine, TavilyEngine
from social_agent.store import SavedStep, Store
from social_agent.web import open_client
from social_agent.writing import MAX_CHARS

MODEL = "ornith:9b"  # the smallest model that passed the claim test
HELP = """\
  s 3 source           use the source's own words for claim 3
  s 3 guess            mark it as your guess, so readers can tell
  s 3 remove           take the sentence out
  s 3 checked REASON   you checked it yourself. Give a reason or a link
  o 2                  start with opening 2
  e                    edit the text
  c                    check again what could not be checked
  allow NAME           allow a private name in this post
  change WORDS         ask the agent to change something
  u                    undo the last change of the text
  cite end             where the sources stand: end, comment or none
  a                    approve this exact text, with its sources
  q                    leave. Everything is saved"""


def home() -> Path:
    return Path(os.environ.get("SOCIAL_AGENT_HOME") or Path.home() / ".social-media-agent")


def build_agent(folder: Path) -> Agent:
    store, profile = Store(folder / "agent.db"), load_profile(folder / "profile.json")
    engines: list[Any] = [SearxngEngine("Google", "google cse"), SearxngEngine("Yahoo", "yahoo")]
    if key := os.environ.get("TAVILY_API_KEY"):
        engines.append(TavilyEngine(key))
    return Agent(
        store,
        OllamaModel(os.environ.get("SOCIAL_AGENT_MODEL") or MODEL),
        Search(store, engines, profile.never_mention),
        open_client(),
        profile,
        on_step=show_progress,
    )


def main(words: Sequence[str] | None = None) -> int:
    chosen = _options().parse_args(words)
    try:
        chosen.run(chosen)
    except (ReplyError, ProfileError, searxng.SearxngError) as e:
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
    new.add_argument("idea")
    new.add_argument("--link", action="append", default=[], help="a page to read")
    new.add_argument("--mine", action="append", default=[], help="your own page or repo")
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
    command("profile", _profile, "where your rules, posts and private names are kept")
    return options


# Commands


def _new(chosen: argparse.Namespace) -> None:
    agent = build_agent(home())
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


def _profile(_: argparse.Namespace) -> None:
    file = home() / "profile.json"
    if not file.exists():
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        file.write_text(json.dumps(Profile().model_dump(), indent=2) + "\n", encoding="utf-8")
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
    answers = store.kept_answers(run_id)
    for question, answer in zip(data["questions"], answers, strict=False):
        print(f"\n{question}\n> {answer}")
    for question in data["questions"][len(answers) :]:
        answer = _ask(f"\n{question}\n> ")
        if answer is None:
            return None
        answers.append(answer)
        store.keep_answers(run_id, answers)
    return {"answers": answers}


def _decision(data: dict[str, Any]) -> dict[str, Any] | None:
    while True:
        line = _ask("\nWhat next? (h for help) > ")
        if line is None:
            return None
        match line.split(maxsplit=3):
            case ["q"]:
                return None
            case ["c"]:
                return {"do": "check_again"}
            case ["change", *_]:
                return {"do": "change", "ask": line.removeprefix("change").strip()}
            case ["u"]:
                return {"do": "undo"}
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
    print(f"{step.number:>4}  {step.name:<18} {_about(step):<60} {seconds:>12}", flush=True)
    if step.error:
        print(f"      failed: {step.error}")
    for sent in step.sent:
        print(f"      sent to {sent['site']}: {sent['words']}")


def _about(step: SavedStep) -> str:
    output = step.output if isinstance(step.output, dict) else {}
    match step.name:
        case "Decide what to do":
            text = f"{output.get('tool', '')} {output.get('query', '')} {output.get('problem', '')}"
        case "Search the web":
            text = output.get("blocked") or f"{len(output.get('results', []))} results"
        case "Take notes":
            text = f"{len(output.get('notes', []))} notes from {step.input}"
        case "Check a claim":
            text = f"{output.get('result', '')}: {step.input}"
        case _:
            text = ""
    text = " ".join(str(text).split())
    return text if len(text) <= 60 else f"{text[:59]}…"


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
    settled = {"source": "source's words", "guess": "your guess", "checked": "you checked it"}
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
