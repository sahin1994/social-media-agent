"""What a person can do with a finished draft: edit it, settle its claims, approve it."""

import re
from collections.abc import Collection, Sequence
from difflib import get_close_matches
from typing import Any, Literal

from pydantic import BaseModel

from social_agent.check import Verdict
from social_agent.claims import Claim, split_draft
from social_agent.profile import find_names
from social_agent.suggest import Change, Suggestion, Version, place_of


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
    sources: Sequence[dict[str, str]] = (),
    suggestion: Suggestion | None = None,
) -> Post:
    """The post after the reply. Every change of the text cancels an approval.

    `sources` are the ones that are shown to readers.
    """
    check_shown(post, reply)
    match reply:
        case {"do": "edit", "text": str(text)}:
            return _edited(post, text)
        case {"do": "accept", "picks": list(picks)}:
            if not suggestion or reply.get("suggestion") != suggestion.id:
                raise ReplyError("This suggestion is gone. Ask for a new one")
            text = reply.get("text", post.text)
            if not isinstance(text, str):
                raise ReplyError("The text is missing")
            return _accept(_edited(post, text), suggestion, picked(suggestion, picks))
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
        case {"do": "cite", "where": "end" | "comment" | "none" as where}:
            if where == post.cite:
                return post
            return post.model_copy(update={"cite": where, "approved": False})
        case {"do": "settle", "claim": int(number), "how": str(how)}:
            if not 1 <= number <= len(post.claims):
                raise ReplyError(f"There is no claim {number}")
            return _settle(post, number - 1, how, str(reply.get("note", "")).strip())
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


_NAMES = {
    "source": "Matched the source",
    "said": "Used what you said",
    "view": "Made it your view",
    "shorter": "Made it shorter",
    "plainer": "Used plainer words",
}


def name_of(reply: dict[str, Any], suggestion: Suggestion | None = None) -> str:
    """What the list of versions says about a change."""
    match reply:
        case {"do": "edit"}:
            return "You edited the text"
        case {"do": "open_with"}:
            return "Another opening"
        case {"do": "settle", "how": "remove"}:
            return "A sentence was removed"
        case {"do": "accept"} if suggestion:
            asked = suggestion.request
            return _NAMES.get(asked.how, f"Changed as you asked: {asked.ask}")
    return "A sentence was changed"


def picked(suggestion: Suggestion, picks: list[Any]) -> list[tuple[Change, Version]]:
    """The chosen versions. A pick is the place of a change and of one of its versions."""
    found = {}
    for pick in picks:
        match pick:
            case [int(change), int(version)] if change >= 0 and version >= 0:
                try:
                    chosen = suggestion.changes[change]
                    found[change] = chosen, chosen.versions[version]
                except IndexError as e:
                    raise ReplyError("There is no such version") from e
                if chosen.done:
                    raise ReplyError("This suggestion is gone. Ask for a new one")
            case _:
                raise ReplyError("There is no such version")
    if not found or len(found) != len(picks):
        raise ReplyError("Choose one version")
    return list(found.values())


def _accept(post: Post, suggestion: Suggestion, chosen: list[tuple[Change, Version]]) -> Post:
    """`post` holds what the person typed meanwhile. Nothing is put in a similar place."""
    places = []
    for change, version in chosen:
        place = place_of(post.text, change)
        if place is None:
            raise ReplyError("This sentence was changed meanwhile, so nothing was replaced")
        places.append((place, version))
    text = post.text
    for place, version in sorted(places, key=lambda p: p[0], reverse=True):
        text = replace_sentence(text, place, version.text)
    if not text:
        raise ReplyError("The post would be empty")

    asked = suggestion.request
    own = _without_draft(post, asked.ask) if asked.how == "ask" else asked.why.strip()
    typed = list(dict.fromkeys([*post.typed, *([own] if own else [])]))
    # A result only counts for the exact sentence that was checked, with what it leans on
    checked = [version.claim for _, version in chosen if version.claim]
    # In the order of the text, so that a screen can show them before they are listed again
    order = {s: i for i, s in reversed(list(enumerate(split_draft(text))))}
    claims = sorted([*post.claims, *checked], key=lambda c: order.get(c.text, len(order)))
    return _changed(post, text, typed=typed, claims=claims)


def _edited(post: Post, text: str) -> Post:
    if not text.strip():
        raise ReplyError("The post would be empty")
    if text.strip() == post.text:
        return post
    return _changed(post, text.strip(), typed=[*post.typed, *_typed(post, text)])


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


def _settle(post: Post, index: int, how: str, note: str) -> Post:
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
    raise ReplyError(f"A claim cannot be settled with: {how}")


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
