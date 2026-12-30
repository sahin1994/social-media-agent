"""Count how often a checker is right, and compare it with the pass mark."""

from collections.abc import Mapping
from typing import NamedTuple

from evals.claims import Label
from social_agent.check import Verdict
from social_agent.numbers import find_numbers, missing_numbers
from social_agent.passages import find_passages, split_source
from social_agent.sources import Source

# At most this many wrong claims shown as supported, and at least this many true ones
PASS_MARK = {"first": (1, 16), "hidden": (3, 32)}


class Score(NamedTuple):
    wrong_shown_supported: int
    wrong_total: int
    true_shown_supported: int
    true_total: int
    unsure: int  # claims the checker left to the person


def score(results: Mapping[str, Verdict], truth: Mapping[str, Label]) -> Score:
    if missing := sorted(truth.keys() - results.keys()):
        raise ValueError(f"no result for {', '.join(missing)}")
    true = [results[i] for i, label in truth.items() if label == Label.supported]
    wrong = [results[i] for i, label in truth.items() if label != Label.supported]
    return Score(
        wrong_shown_supported=wrong.count(Verdict.SUPPORTED),
        wrong_total=len(wrong),
        true_shown_supported=true.count(Verdict.SUPPORTED),
        true_total=len(true),
        unsure=(true + wrong).count(Verdict.COULDNT_CHECK),
    )


def passed(s: Score, set_name: str) -> bool:
    most_wrong, fewest_true = PASS_MARK[set_name]
    return s.wrong_shown_supported <= most_wrong and s.true_shown_supported >= fewest_true


def numbers_only(claim: str, source: Source) -> Verdict:
    """The simple method to beat: the closest passage, and whether it has the claim's numbers."""
    found = find_passages(claim, split_source(source), limit=1)
    if not found:
        return Verdict.NOT_FOUND
    if find_numbers(claim) and missing_numbers(claim, found[0].text):
        return Verdict.DOESNT_MATCH
    return Verdict.SUPPORTED
