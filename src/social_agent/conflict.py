"""One source supports a claim and another seems to disagree. Do they really?"""

from collections.abc import Sequence
from typing import ClassVar, Literal

from pydantic import BaseModel

from social_agent.model import Model, ModelError, ModelUnavailable
from social_agent.passages import NO_TAGS, Quote

_PROMPT = """\
Source A supports a claim. Can the words of source B be true at the same time as the claim?

- about_b: in a few words, what B speaks about: who or what, which test or group, and when.
- answer: "no" if B speaks about the same thing as the claim and says something that cannot be \
true together with it: another number for the same measurement, another date, or the opposite \
result. "yes" in every other case: B speaks about another group, test, time or measurement, adds \
a detail, or does not mention what the claim says.

Examples:
Claim: The bridge is 300 m long. B: The bridge is 410 m long. answer: no
Claim: The bridge is 300 m long. B: The bridge was painted in 1990. answer: yes
Claim: The bridge is 300 m long. B: The old tunnel is 410 m long. answer: yes
Claim: Walking helps the memory. B: Walking did not change how well people remembered. answer: no
Claim: Walkers expected a gain of 10%. B: Their real gain was 2%. answer: yes

<source_a>
{supports}
</source_a>
<source_b>
{other}
</source_b>

Claim: {claim}"""


class Together(BaseModel):
    example: ClassVar[str] = '{"about_b": "another group, in a later test", "answer": "yes"}'

    about_b: str
    answer: Literal["yes", "no"]


def really_disagree(
    claim: str, supports: Sequence[Quote], other: Sequence[Quote], model: Model
) -> bool:
    """Without a clear answer they do, because then a person should look."""

    def lines(quotes: Sequence[Quote]) -> str:
        return "\n".join(q.text for q in quotes).translate(NO_TAGS)

    prompt = _PROMPT.format(claim=claim, supports=lines(supports), other=lines(other))
    try:
        return model.ask(prompt, Together).answer == "no"
    except ModelUnavailable:
        raise
    except ModelError:
        return True
