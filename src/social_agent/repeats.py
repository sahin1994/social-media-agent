"""Find old posts that are about the same thing. Only words are compared, so it takes no time."""

import math
import re
from collections.abc import Sequence

from social_agent.passages import COMMON

ALIKE = 0.5  # from here on a person would say "you wrote about this"
MIN_SHARED = 2  # one word in common says nothing
_ENDING = re.compile(r"(?<=\w{3})(?:ings?|ers?|ed|es|ly|s|e)$")


def words_in(text: str) -> set[str]:
    """Without common words and endings: "tested" and "tests" are the same."""
    found = re.findall(r"[^\W_]+", text.lower().replace("\u2019", "'").replace("'", ""))
    return {_ENDING.sub("", w) for w in found if w not in COMMON and len(w) > 1}


def likeness(idea: str, posts: Sequence[str]) -> list[float]:
    """For each post, how much of the idea is in it, from 0 to 1.

    A word that stands in most of the posts, such as "agent", counts little.
    """
    wanted, known = words_in(idea), [words_in(p) for p in posts]
    weight = {w: math.log((len(posts) + 2) / (sum(w in k for k in known) + 1)) for w in wanted}
    whole = sum(weight.values())
    return [
        sum(weight[w] for w in wanted & k) / whole if len(wanted & k) >= MIN_SHARED else 0.0
        for k in known
    ]


def find_repeats(idea: str, posts: Sequence[str], most: int = 3) -> list[str]:
    """The old posts about the same thing, the closest first."""
    found = sorted(zip(likeness(idea, posts), posts, strict=True), key=lambda x: -x[0])
    return [post for like, post in found[:most] if like >= ALIKE]
