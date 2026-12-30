"""Does the agent notice when a draft says something the person never said?

uv run python -m evals.own_words --model ornith:9b
"""

import argparse
import json
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from social_agent.check import Verdict
from social_agent.claims import Claim, check, words_of
from social_agent.model import Model, OllamaModel

FOLDER = Path(__file__).parent / "claim_sets"


def judge(groups: Iterable[dict], model: Model) -> Iterator[tuple[str, bool, Claim]]:
    """Each sentence, whether the person said it, and what the agent decided."""
    for group in groups:
        words = words_of(group["said"][0], group["said"][1:])
        for text, really_said in group["sentences"]:
            claim = Claim(text=text, kind="own")
            yield text, really_said, check(claim, words, [], [], [], model, lambda _: ([], []))


def main() -> None:
    options = argparse.ArgumentParser(description="Check invented experiences")
    options.add_argument("--model", default="ornith:9b")
    options.add_argument(
        "--set", default="own-words", help="own-words-new was not used to improve it"
    )
    chosen = options.parse_args()
    model = OllamaModel(chosen.model)
    groups = json.loads((FOLDER / f"{chosen.set}.json").read_text())
    with ThreadPoolExecutor(2) as pool:
        done = [x for found in pool.map(lambda g: list(judge([g], model)), groups) for x in found]
    for text, really_said, claim in done:
        if (claim.result == Verdict.YOUR_WORDS) != really_said:
            print(f"wrong: {text} -> {claim.result}: {claim.reason}")
    for name, kind in (("really said", True), ("invented", False)):
        passed = [c.result == Verdict.YOUR_WORDS for _, said, c in done if said == kind]
        print(f"{name}: {sum(passed)} of {len(passed)} shown as Your words")


if __name__ == "__main__":
    main()
