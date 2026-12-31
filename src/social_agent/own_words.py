"""Check that a sentence about the person says only what they really said.

This is stricter than the check against sources. A source may be rounded or put in other words,
but the agent may not add a feeling, a reason or a result to someone's own experience.
"""

import re
from typing import ClassVar, Literal

from pydantic import BaseModel

from social_agent.check import Check, Verdict, check_claim
from social_agent.model import Model, ModelError, ModelUnavailable
from social_agent.numbers import missing_numbers
from social_agent.passages import NO_TAGS, numbered_sentences
from social_agent.sources import Source
from social_agent.writing import speaks_of_self

_PROMPT = """\
A ghostwriter wrote a sentence for a person, who will publish it under their own name. Would the \
person say "yes, that is what I told you"?

- sentences: the numbers of what the person said that the sentence is based on. Empty if there \
is nothing.
- new_words: copy the words of the sentence that tell something the person did not say: another \
experience, action, result, number, time, reason, feeling, comparison or opinion. Leave it empty \
if there are none. The same thing in other words is not new. Leaving something out is fine.
- answer: "yes" if the person said all of it, in these or other words. "no" if they did not.

A view about other people or things in general does not mean that it happened to the person.

Examples:
The person said: [1] Meetings make people tired. [2] On Sundays I cook for four people.
Sentence: Sunday is the day I cook. sentences: [2]. new_words: (empty). answer: yes
Sentence: To me, meetings wear people out. sentences: [1]. new_words: (empty). answer: yes
Sentence: I make food for four at the end of the week. sentences: [2]. new_words: (empty). \
answer: yes
Sentence: I cook on Sundays because it relaxes me. sentences: [2]. new_words: because it relaxes \
me. answer: no
Sentence: I am tired of meetings. sentences: [1]. new_words: I am tired. answer: no

The person said:
<said>
{said}
</said>

{before}Sentence: {sentence}"""

_VIEW = re.compile(
    r"^(?:I (?:think|believe|feel|find)(?: that)?|to me|for me|in my view),?\s*", re.I
)


class Compared(BaseModel):
    example: ClassVar[str] = '{"sentences": [2], "new_words": "", "answer": "yes"}'

    sentences: list[int]
    new_words: str
    answer: Literal["yes", "no"]


def check_own_words(sentence: str, words: Source, model: Model, context: str = "") -> Check:
    """Page 1 of `words` is the idea, the other pages are what the person told about it."""
    said = numbered_sentences(words)
    prompt = _PROMPT.format(
        said="\n".join(f"[{i}] {q.text}" for i, q in enumerate(said, 1)).translate(NO_TAGS),
        before=f"The words before it: {context}\n" if context else "",
        sentence=sentence,
    )
    try:
        answer = model.ask(prompt, Compared)
    except ModelUnavailable:
        raise
    except ModelError as e:
        return Check(claim=sentence, verdict=Verdict.COULDNT_CHECK, reason=str(e))

    quotes = [said[n - 1] for n in dict.fromkeys(answer.sentences) if 1 <= n <= len(said)]
    new = _new_words(answer.new_words, sentence)
    # "Tools make people slower" does not mean "I am slower"
    of_others = is_about_self(sentence) and all(
        q.page == 1 and not is_about_self(q.text) for q in quotes
    )
    if quotes and of_others:
        reason = "You said this in general, not about yourself"
        return Check(claim=sentence, verdict=Verdict.DOESNT_MATCH, reason=reason, quotes=quotes)
    numbers = missing_numbers(sentence, " ".join(q.text for q in said))
    agreed = answer.answer == "yes"
    if quotes and not agreed and not new and not numbers:
        # A "no" that cannot name the new words is often wrong, so the other question decides
        agreed = check_claim(sentence, [words], model, context=context).verdict == Verdict.SUPPORTED
    if quotes and agreed and not new and not numbers:
        return Check(
            claim=sentence, verdict=Verdict.YOUR_WORDS, reason="You said it", quotes=quotes
        )
    new = new or ", ".join(n.text for n in numbers)
    return Check(
        claim=sentence,
        verdict=Verdict.DOESNT_MATCH,
        reason=f"You didn't say this{f': {new}' if new else ''}",
        quotes=quotes,
        difference=new or _all_new(answer.new_words, sentence),
    )


def is_about_self(sentence: str) -> bool:
    """It tells something about the person, and not only what they think of something else."""
    return speaks_of_self(_VIEW.sub("", sentence))


def _all_new(named: str, sentence: str) -> str:
    whole = sentence.strip(" .,\"'").lower()
    return sentence if whole and whole in named.lower() else ""


def _new_words(named: str, sentence: str) -> str:
    """What the model named, if it stands in the sentence and is only a part of it."""
    new = _VIEW.sub("", named).strip(" .,\"'")
    whole = sentence.strip(" .,\"'")
    # Other words are about something the sentence left out, which is fine
    return new if new.lower() in whole.lower() and len(new) < len(_VIEW.sub("", whole)) else ""
