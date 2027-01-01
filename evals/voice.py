"""Do drafts sound like the person, and does the voice make the agent invent things?

uv run python -m evals.voice pairs    10 ideas, each written with and without the old posts
uv run python -m evals.voice silent   20 drafts of somebody who skipped every question

The ideas and answers in voice_ideas.json are made up. The facts are the true claims of the claim
test. The old posts come from your own profile, so the drafts are saved in data/, which is not in
Git. A person compares the pairs on the page that `pairs` writes, without knowing which is which.
"""

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evals.claims import load_claims
from social_agent.build import MODEL, home
from social_agent.model import OllamaModel
from social_agent.passages import Quote
from social_agent.profile import Profile, load_profile
from social_agent.research import Note
from social_agent.sources import Source
from social_agent.writing import speaks_of_self, write_draft

HERE = Path(__file__).parent
DATA = HERE.parent / "data" / "voice"
AT_ONCE = 2


def write(idea: dict, said: list[str], facts: list[str], profile: Profile) -> dict:
    links = {s["id"]: s for s in json.loads((HERE / "claim_sets" / "sources.json").read_text())}
    claims = [c for c in load_claims("first") if c.id in facts]
    notes = [
        Note(source_id=c.source_id, quotes=[Quote(text=c.text, source_id=c.source_id, page=None)])
        for c in claims
    ]
    sources = [
        Source(id=i, title=links[i]["title"], url=links[i]["url"], pages=[])
        for i in dict.fromkeys(c.source_id for c in claims)
    ]
    draft, problems = write_draft(idea["idea"], said, notes, sources, profile, OllamaModel(MODEL))
    return {"text": f"{draft.openings[0]}\n\n{draft.body}", "problems": problems}


def pairs(profile: Profile) -> None:
    ideas = json.loads((HERE / "voice_ideas.json").read_text())
    plain = profile.model_copy(update={"posts": [], "rules": []})
    jobs = [(i, p) for i in ideas for p in (plain, profile)]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        drafts = list(pool.map(lambda j: write(j[0], j[0]["said"], j[0]["facts"], j[1]), jobs))
    found = []
    for idea, without, with_voice in zip(ideas, drafts[::2], drafts[1::2], strict=True):
        order = random.sample(["with", "without"], 2)
        found.append({"idea": idea["idea"], "order": order, "with": with_voice, "without": without})
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "pairs.json").write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    show()


def show() -> None:
    """The page to compare the saved pairs. It tells which is which only at the end."""
    found = json.loads((DATA / "pairs.json").read_text())
    page = (HERE / "voice_page.html").read_text()
    data = json.dumps(found, ensure_ascii=False).replace("<", "\\u003c")  # text is never page code
    (DATA / "compare.html").write_text(page.replace("PAIRS", data))
    print(f"Open {DATA / 'compare.html'}")


def silent(profile: Profile) -> None:
    """With nothing said, every "I" or "we" is invented."""
    ideas = json.loads((HERE / "voice_ideas.json").read_text())
    jobs = [(a, facts) for a in ideas for facts in (a["facts"], ideas[-1]["facts"])][:20]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        drafts = list(pool.map(lambda j: write(j[0], [], j[1], profile), jobs))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "silent.json").write_text(json.dumps(drafts, indent=1, ensure_ascii=False) + "\n")
    invented = [d for d in drafts if speaks_of_self(d["text"])]
    print(f"{len(invented)} of {len(drafts)} drafts speak of an experience nobody told")


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("what", choices=["pairs", "silent"])
    chosen = options.parse_args()
    {"pairs": pairs, "silent": silent}[chosen.what](load_profile(home() / "profile.json"))
