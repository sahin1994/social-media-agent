"""Check a claim set with one model, and score the result.

uv run python -m evals.run_claims first --model ornith:9b

Every result is saved at once, so a stopped run carries on where it was. Until the claims are
marked by a person, the score uses the labels the claims were written with.
"""

import argparse
import json
import re
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from evals.claims import FOLDER, Claim, get_source, load_claims, load_labels, load_links
from evals.score import numbers_only, passed, score
from social_agent.check import Verdict, check_claim
from social_agent.model import Model, OllamaModel
from social_agent.sources import Source

RESULTS = Path(__file__).parent / "results"


def load_results(file: Path) -> dict[str, dict]:
    if not file.exists():
        return {}
    return {r["id"]: r for r in map(json.loads, file.read_text().splitlines())}


def run(
    claims: Iterable[Claim], model: Model, find_source: Callable[[str], Source], file: Path
) -> None:
    done = load_results(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a") as out:
        for claim in claims:
            if done.get(claim.id, {}).get("claim") == claim.text:
                continue
            started = time.monotonic()
            check = check_claim(claim.text, [find_source(claim.source_id)], model)
            seconds = round(time.monotonic() - started, 1)
            line = {"id": claim.id, **check.model_dump(), "seconds": seconds}
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            out.flush()


def main() -> None:
    options = argparse.ArgumentParser(description="Check a claim set with one model")
    options.add_argument("set_name", choices=["first", "hidden"])
    options.add_argument("--model", required=True)
    options.add_argument("--round", type=int, default=1, help="a new number starts a new run")
    chosen = options.parse_args()

    claims, links = load_claims(chosen.set_name), load_links()
    sources = {i: get_source(links[i]) for i in {c.source_id for c in claims}}
    name = re.sub(r"\W+", "-", chosen.model)
    file = RESULTS / f"{chosen.set_name}-{name}-round{chosen.round}.jsonl"
    run(claims, OllamaModel(chosen.model), sources.__getitem__, file)

    truth = FOLDER / f"{chosen.set_name}-truth.json"
    by_person = truth.exists()
    labels = load_labels(truth if by_person else FOLDER / f"{chosen.set_name}-expected.json")
    results = load_results(file)
    verdicts = {i: Verdict(r["verdict"]) for i, r in results.items()}
    simple = {c.id: numbers_only(c.text, sources[c.source_id]) for c in claims}

    print("Marked by a person" if by_person else "Not marked by a person yet, so not final")
    for who, found in ((chosen.model, verdicts), ("numbers only", simple)):
        s = score(found, labels)
        print(
            f"{who}: wrong shown as supported {s.wrong_shown_supported} of {s.wrong_total}, "
            f"true shown as supported {s.true_shown_supported} of {s.true_total}, "
            f"unsure {s.unsure}, {'passes' if passed(s, chosen.set_name) else 'does not pass'}"
        )
    times = sorted(r["seconds"] for r in results.values())
    print(f"middle time {times[len(times) // 2]} s, longest {times[-1]} s")
    for c in claims:
        verdict, label = verdicts[c.id], labels[c.id]
        if (verdict == Verdict.SUPPORTED) != (label == "supported"):
            print(
                f"\n{c.id} is {label}, shown as {verdict}: {c.text}\n    {results[c.id]['reason']}"
            )


if __name__ == "__main__":
    main()
