"""What a person can do with a finished draft: edit it, settle its claims, approve it."""

import re
from collections.abc import Collection, Sequence
from difflib import get_close_matches
from typing import Any, Literal

from pydantic import BaseModel

from social_agent.check import Verdict
from social_agent.claims import Claim, split_draft, with_context
from social_agent.profile import find_names

GUESS = "My guess: "
MAX_ASK = 500  # characters


class ReplyError(Exception):
    """This reply cannot be used. Nothing was changed."""


class Post(BaseModel):
    """A draft in review."""

    text: str
    openings: list[str] = []
    opening: str = ""  # the one the text starts with
    claims: list[Claim] = []
    typed: list[str] = []  # sentences the person wrote into the draft
    written: list[str] = []  # sentences the model wrote, also those that are gone
    allowed: list[str] = []  # private names the person allowed for this post
    approved: bool = False
    cite: Literal["end", "comment", "none"] = "end"  # where the sources are shown
    version: int = 0  # 0 if it was written before versions were kept


def sources_text(sources: Sequence[dict[str, str]]) -> str:
    return "\n".join(["Sources:", *(f"- {s['title']}: {s['url']}" for s in sources)])


def final_text(post: Post, sources: Sequence[dict[str, str]]) -> str:
    """Exactly what is copied and published."""
    if post.cite != "end" or not sources:
        return post.text
    return f"{post.text}\n\n{sources_text(sources)}"


def why_not(
    post: Post, never_mention: Sequence[str], sources: Sequence[dict[str, str]] = ()
) -> list[str]:
    """What still stands in the way of approval."""
    still_open = [i for i, c in enumerate(post.claims, 1) if c.open]
    names = names_left(post, never_mention, sources)
    reasons = []
    if not post.text.strip():
        reasons.append("The post is empty")
    if still_open:
        reasons.append(f"These claims are open: {', '.join(map(str, still_open))}")
    if names:
        reasons.append(f"These private names are in the text or its sources: {', '.join(names)}")
    return reasons


def names_left(
    post: Post, never_mention: Sequence[str], sources: Sequence[dict[str, str]] = ()
) -> list[str]:
    shown = post.text if post.cite == "none" else f"{post.text}\n{sources_text(sources)}"
    return [n for n in find_names(shown, never_mention) if n not in post.allowed]


def apply(
    post: Post,
    reply: dict[str, Any],
    never_mention: Sequence[str],
    titles: dict[str, str],
    sources: Sequence[dict[str, str]] = (),
) -> Post:
    """The post after the reply. Every change of the text cancels an approval.

    `titles` names all sources of the run. `sources` are the ones that are shown to readers.
    """
    check_shown(post, reply)
    match reply:
        case {"do": "edit", "text": str(text)}:
            if not text.strip():
                raise ReplyError("The post would be empty")
            if text.strip() == post.text:
                return post
            return _changed(post, text.strip(), typed=[*post.typed, *_typed(post, text)])
        case {"do": "check_again"}:
            claims = [
                c.model_copy(update={"result": None})
                if c.open and c.result == Verdict.COULDNT_CHECK
                else c
                for c in post.claims
            ]
            return post.model_copy(update={"claims": claims})
        case {"do": "open_with", "number": int(number)}:
            return _open_with(post, number)
        case {"do": "change", "ask": str(ask)}:
            # The model writes it later. Here it is only checked that this can be done
            if not 0 < len(ask.strip()) <= MAX_ASK:
                raise ReplyError(f"Say what to change in at most {MAX_ASK} characters")
            number = reply.get("claim", 0)
            if not isinstance(number, int) or not 0 <= number <= len(post.claims):
                raise ReplyError(f"There is no sentence {number}")
            return post
        case {"do": "cite", "where": "end" | "comment" | "none" as where}:
            if where == post.cite:
                return post
            return post.model_copy(update={"cite": where, "approved": False})
        case {"do": "settle", "claim": int(number), "how": str(how)}:
            if not 1 <= number <= len(post.claims):
                raise ReplyError(f"There is no claim {number}")
            return _settle(post, number - 1, how, str(reply.get("note", "")).strip(), titles)
        case {"do": "allow_name", "name": str(name)}:
            if name not in names_left(post, never_mention, sources):
                raise ReplyError(f"{name} is not one of the names found")
            return post.model_copy(update={"allowed": [*post.allowed, name]})
        case {"do": "approve"}:
            if reasons := why_not(post, never_mention, sources):
                raise ReplyError(". ".join(reasons))
            return post.model_copy(update={"approved": True})
    raise ReplyError(f"This cannot be done: {reply}")


def check_shown(post: Post, reply: dict[str, Any]) -> None:
    """What the person decides is about the text they saw."""
    if reply.get("shown", post.text) != post.text:
        raise ReplyError("The post was changed in another window. Look at it again first")


def restored(post: Post, saved: Post) -> Post:
    """An older version with its results. It is not an edit, so nothing of it counts as typed.

    What the person decided about the post and not about its text stays as it is now.
    """
    kept = {"cite": post.cite, "allowed": post.allowed, "written": _written(post)}
    return saved.model_copy(update={**kept, "approved": False})


def name_of(reply: dict[str, Any]) -> str:
    """What the list of versions says about a change."""
    match reply:
        case {"do": "edit"}:
            return "You edited the text"
        case {"do": "open_with"}:
            return "Another opening"
        case {"do": "settle", "how": "remove"}:
            return "A sentence was removed"
    return "A sentence was changed"


def changed_by_model(post: Post, ask: str, text: str) -> Post:
    """What the person asked for are their words. What the model wrote is not."""
    asked = [own] if (own := _without_draft(post, ask)) else []
    return _changed(post, text, typed=[*post.typed, *asked])


def _written(post: Post) -> list[str]:
    """What the model wrote so far, with the text as it stands now."""
    now = [s for s in split_draft(post.text) if s not in post.typed]
    return list(dict.fromkeys([*post.written, *now]))


def _of_model(post: Post) -> list[str]:
    """Sentences that do not become the person's by being typed or quoted again."""
    openings = [s for opening in post.openings for s in split_draft(opening)]
    return [*split_draft(post.text), *post.written, *openings]


def _without_draft(post: Post, ask: str) -> str:
    """Who says "take this out" and quotes a sentence did not say that sentence."""
    for sentence in sorted(_of_model(post), key=len, reverse=True):
        if len(_words(sentence)) > 2:
            quoted = rf"\b{re.escape(sentence.strip(' .!?'))}(?!\w)"
            ask = re.sub(quoted, " ", ask, flags=re.IGNORECASE)
    return " ".join(ask.split())


def _typed(post: Post, new: str) -> list[str]:
    """Sentences with a word of the person. Correcting a comma or the spelling, or putting
    back a sentence of the model, does not make it theirs."""
    before, after = split_draft(post.text), split_draft(new)
    replaced = {w for p in before if p not in after for w in _words(p)}
    others = [replaced, *(set(_words(s)) for s in _of_model(post))]
    return [
        p for p in after if p not in before and all(_new_words(_words(p), old) for old in others)
    ]


def _new_words(words: Sequence[str], old: Collection[str]) -> list[str]:
    """Another number is always new. Another spelling of an old word is not."""
    return [
        w for w in words
        if w not in old and (not w.isalpha() or not get_close_matches(w, old, 1, 0.8))
    ]  # fmt: skip


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _open_with(post: Post, number: int) -> Post:
    if not 1 <= number <= len(post.openings):
        raise ReplyError(f"There is no opening {number}")
    if not post.opening or not post.text.startswith(post.opening):
        raise ReplyError("The first line was changed by hand, so edit it there")
    opening = post.openings[number - 1]
    return _changed(post, opening + post.text[len(post.opening) :], opening=opening)


def _settle(post: Post, index: int, how: str, note: str, titles: dict[str, str]) -> Post:
    claim = post.claims[index]
    if not claim.open:
        raise ReplyError("This claim needs nothing")
    if how == "checked":
        if claim.kind == "fact" and not note:
            raise ReplyError("Give a reason or a link for a fact you checked yourself")
        note = note or "The person says so"
        claims = list(post.claims)
        claims[index] = claim.model_copy(update={"settled": "checked", "note": note})
        return post.model_copy(update={"claims": claims})
    if how == "remove":
        text = replace_sentence(post.text, index, "")
        if not text:
            raise ReplyError("The post would be empty")
        return _changed(post, text)
    if how == "guess":
        done = {"kind": "own", "result": Verdict.YOUR_WORDS, "reason": "Marked as your guess"}
        return _reworded(
            post,
            index,
            GUESS + claim.text.removeprefix(GUESS),
            {**done, "quotes": [], "settled": how},
        )
    if how == "source":
        if not claim.quotes:
            raise ReplyError("No source says anything about this claim")
        quote = claim.quotes[0]
        by_person = quote.source_id == "you"
        title = titles.get(quote.source_id, "the source")
        # The full stop comes last, so that the next sentence is still seen as a new one
        cited = f'According to "{title}": "{quote.text.rstrip(".")}".'
        words = quote.text if by_person else cited
        done = {
            "result": Verdict.YOUR_WORDS if by_person else Verdict.SUPPORTED,
            "reason": "These are your words" if by_person else "These are the source's own words",
        }
        return _reworded(post, index, words, {**done, "quotes": [quote], "settled": how})
    raise ReplyError(f"A claim cannot be settled with: {how}")


def _reworded(post: Post, index: int, words: str, done: dict[str, Any]) -> Post:
    """Put other words in the place of a claim, and keep the result that comes with them."""
    words = words.strip()
    words = words[:1].upper() + words[1:]
    if not words.endswith((".", "!", "?")):
        words += "."
    changed = _changed(post, replace_sentence(post.text, index, words))
    old, pieces = split_draft(post.text), split_draft(changed.text)
    if pieces != [*old[:index], *split_draft(words), *old[index + 1 :]]:
        return changed  # the words ran into another sentence, so it is all checked again
    keys = with_context(pieces)
    new = range(index, index + len(split_draft(words)))
    kind = done.get("kind", post.claims[index].kind)
    settled = [
        Claim(text=text, before=before, **{**done, "kind": kind})
        for before, text in (keys[i] for i in new)
    ]
    return changed.model_copy(update={"claims": [*post.claims, *settled]})


def _changed(post: Post, text: str, **more: Any) -> Post:
    kept = {"approved": False, "written": _written(post)}
    return post.model_copy(update={"text": text, **kept, **more})


def replace_sentence(text: str, index: int, new: str) -> str:
    """Replace one sentence. The same words may stand in the text twice, so it is counted."""
    start = end = 0
    for piece in split_draft(text)[: index + 1]:
        start = text.index(piece, end)
        end = start + len(piece)
    before, after = text[:start], text[end:]
    if not new:  # leave no double space or empty line behind
        if not before or before.endswith("\n"):
            after = after.lstrip(" ") if after.strip(" ")[:1] != "\n" else after.lstrip()
        elif after[:1] in ("", "\n"):
            before = before.rstrip(" ")
        else:
            after = after.lstrip(" ")
    return (before + new + after).strip()
