"""Can the agent tell a source that disagrees from one that speaks of something else?

uv run python -m evals.conflicts --model ornith:9b
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from social_agent.conflict import really_disagree
from social_agent.model import OllamaModel
from social_agent.passages import Quote

FOLDER = Path(__file__).parent / "claim_sets"


def main() -> None:
    options = argparse.ArgumentParser(description="Check sources that disagree")
    options.add_argument("--model", default="ornith:9b")
    options.add_argument("--set", default="conflicts", help="conflicts was used to improve it")
    chosen = options.parse_args()
    model = OllamaModel(chosen.model)
    cases = json.loads((FOLDER / f"{chosen.set}.json").read_text())

    def ask(case: dict) -> bool:
        quote = {k: [Quote(text=case[k], source_id=k, page=None)] for k in ("supports", "other")}
        return really_disagree(case["claim"], quote["supports"], quote["other"], model)

    with ThreadPoolExecutor(2) as pool:
        found = list(pool.map(ask, cases))
    for case, answer in zip(cases, found, strict=True):
        if answer != case["conflict"]:
            print(f"wrong: {case['claim']} / {case['other']} -> {'against' if answer else 'fine'}")
    for name, kind in (("real conflicts found", True), ("false alarms", False)):
        answers = [a for a, c in zip(found, cases, strict=True) if c["conflict"] == kind]
        print(f"{name}: {sum(answers)} of {len(answers)}")


if __name__ == "__main__":
    main()
