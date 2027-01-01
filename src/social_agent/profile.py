"""What the person told the agent about themselves, and the names that must stay private."""

import json
import os
import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Any, Literal, Self
from urllib.parse import unquote

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from social_agent.web import SourceBlocked, check_address

MAX_VOICE = 3  # posts the model reads before it writes
MAX_POSTS = 300
MAX_POST = 10_000  # characters
MAX_LINES = 20  # topics, rules or places
MAX_LINE = {"topics": 100, "rules": 300}  # characters
_ARCHIVES = frozenset(
    "astro-ph cond-mat cs econ eess gr-qc hep-ex hep-lat hep-ph hep-th math math-ph nlin nucl-ex "
    "nucl-th physics q-bio q-fin quant-ph stat".split()
)
_SUBJECT = re.compile(
    r"(?:https?://)?(?:www\.)?(?:arxiv\.org/list/)?([a-z-]+)(?:\.([a-z-]+))?", re.I
)
_REPO = re.compile(r"(?:(?:https?://)?(?:www\.)?github\.com/)?([\w-]+)/([\w.-]+)(?:/.*)?")
_BOLD = re.compile("[\U0001d400-\U0001d7ff]")  # letters made of special signs

_UNSEEN = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")  # signs with no width
_APOSTROPHES = str.maketrans(dict.fromkeys("\u2018\u2019\u02bc\u0060\u00b4", "'"))
_BREAK = "\x1f"
_CAPITAL, _SMALL = "A-Z\u00c0-\u00de", "a-z\u00df-\u00ff"
# Inside AcmeCorp and ACMECorp a new word begins at the C
_NEW_WORD = re.compile(
    rf"(?<=[{_SMALL}0-9])(?=[{_CAPITAL}])|(?<=[{_CAPITAL}])(?=[{_CAPITAL}][{_SMALL}])"
)


class ProfileError(Exception):
    """The profile could not be read, so nobody knows which names are private."""


class PrivateName(Exception):
    def __init__(self, names: list[str]):
        # Not which one: this text can reach the model
        super().__init__("It contains a name from your private list")
        self.names = names


class WrongProfile(Exception):
    """This cannot be saved. The text says why."""


class OldPost(BaseModel):
    """A post the person wrote before."""

    text: str
    day: str = ""  # as 2026-05-31
    voice: bool = False  # drafts should sound like it

    @field_validator("text")
    @classmethod
    def _clean(cls, text: str) -> str:
        text = _BOLD.sub(lambda m: unicodedata.normalize("NFKC", m[0]), _UNSEEN.sub("", text))
        text = "\n".join(line.strip() for line in text.splitlines())
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    @field_validator("day")
    @classmethod
    def _day(cls, day: str) -> str:
        try:
            return date.fromisoformat(day).isoformat() if day else ""
        except ValueError as e:
            raise ValueError("Write the day like this: 2026-05-31") from e


class Place(BaseModel):
    """Where to look for topics. Only its form is checked here, nothing is opened."""

    kind: Literal["news", "papers", "repo", "folder"]
    where: str

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        where = self.where.strip()
        match self.kind:
            case "news":
                self.where = _feed_address(where)
            case "papers":
                self.where = _subject(where)
            case "repo":
                found = _REPO.fullmatch(where.rstrip("/"))
                name = found[2].removesuffix(".git") if found else ""
                if not found or not name.strip("."):
                    raise ValueError("Write a repo like this: owner/name")
                self.where = f"{found[1]}/{name}"
            case "folder":
                folder = Path(os.path.expanduser(where))  # leaves an unknown ~name as it is
                if not where or not folder.is_absolute():
                    raise ValueError("Write the whole path of the folder")
                self.where = str(folder)
        return self


def _feed_address(where: str) -> str:
    address = where if "://" in where else f"https://{where}"
    try:
        if " " in where:
            raise SourceBlocked("This is not a web address")
        return str(check_address(address))
    except SourceBlocked as e:
        raise ValueError(f"{where}: {e.reason}") from e


def _subject(where: str) -> str:
    """cs.AI, also from the address of its list. "daily" is the list of Hugging Face."""
    if where.lower() == "daily":
        return "daily"
    found = _SUBJECT.match(where)
    archive, part = (found[1].lower(), found[2] or "") if found else ("", "")
    rest = where[found.end() :] if found else where
    if archive not in _ARCHIVES or (rest and not rest.startswith("/")):
        raise ValueError('Write an arXiv subject like this: cs.AI. Or "daily" for the daily list')
    return f"{archive}.{part.upper() if len(part) == 2 else part.lower()}" if part else archive


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled "never_mention" must not pass

    topics: list[str] = []
    rules: list[str] = []
    posts: list[OldPost] = []
    places: list[Place] = []
    never_mention: list[str] = []

    @field_validator("never_mention")
    @classmethod
    def _each_spelling_once(cls, names: list[str]) -> list[str]:
        """Capitals count: "AcmeCorp" also finds "Acme Corp", and "acmecorp" does not."""
        return list(dict.fromkeys(filter(None, (" ".join(x.split()) for x in names))))

    @field_validator("topics", "rules")
    @classmethod
    def _each_once(cls, lines: list[str]) -> list[str]:
        once: dict[str, str] = {}
        for line in filter(None, (" ".join(x.split()) for x in lines)):
            once.setdefault(line.casefold(), line)
        return list(once.values())

    @field_validator("posts")
    @classmethod
    def _each_post_once(cls, posts: list[OldPost]) -> list[OldPost]:
        once: dict[str, OldPost] = {}
        for post in posts:
            if post.text:
                same = once.setdefault(post.text, post)
                same.voice, same.day = same.voice or post.voice, same.day or post.day
        return list(once.values())

    @field_validator("places")
    @classmethod
    def _each_place_once(cls, places: list[Place]) -> list[Place]:
        return list({(p.kind, p.where.lower()): p for p in reversed(places)}.values())[::-1]

    @property
    def samples(self) -> list[str]:
        """The posts that show how the person sounds."""
        return [p.text for p in self.posts if p.voice]


def load_profile(path: Path) -> Profile:
    if not path.exists():
        return Profile()
    try:
        return Profile.model_validate(_with_old_posts(json.loads(path.read_text("utf-8"))))
    except (OSError, ValueError, ValidationError) as e:
        raise ProfileError(f"{path} could not be read: {e}") from e


def _with_old_posts(saved: Any) -> Any:
    """Before there were old posts, a profile had "samples": texts to sound like."""
    if not isinstance(saved, dict) or not isinstance(samples := saved.get("samples"), list):
        return saved
    posts = [{"text": text, "voice": i < MAX_VOICE} for i, text in enumerate(samples)]
    rest = {name: value for name, value in saved.items() if name != "samples"}
    return {**rest, "posts": [*rest.get("posts", []), *posts]}


_changing = Lock()


def change_profile(
    path: Path, changes: dict[str, Any], was: dict[str, Any] | None = None
) -> Profile:
    """Change only what is named. `was` is what the window showed before the change: with it,
    what another window saved in the same list meanwhile stays."""
    with _changing:
        old = load_profile(path)
        try:
            new = Profile.model_validate({**old.model_dump(), **changes})
            before = Profile.model_validate({**old.model_dump(), **(was or {})})
        except ValidationError as e:
            raise WrongProfile(_first_problem(e)) from e
        for name in changes.keys() & (was or {}).keys():
            setattr(new, name, _both(*(getattr(p, name) for p in (before, old, new))))
        _check_size(new, old)
        for place in new.places:  # a folder that went away later is only a note in the search
            is_new = place not in old.places
            if is_new and place.kind == "folder" and not Path(place.where).is_dir():
                raise WrongProfile(f"There is no such folder: {place.where}")
        save_profile(path, new)
        return new


def _both[T](was: list[T], now: list[T], new: list[T]) -> list[T]:
    """The list `new` of this window, with what another window changed from `was` to `now`."""

    def by_name(entries: list[T]) -> dict[Any, T]:
        return {_name(entry): entry for entry in entries}

    before, there = by_name(was), by_name(now)
    both = {}
    for name, entry in by_name(new).items():
        if name not in before or entry != before[name]:
            both[name] = entry  # this window added or changed it
        elif name in there:
            both[name] = there[name]
    added = {name: e for name, e in there.items() if name not in before and name not in both}
    return [*both.values(), *added.values()]


def _name(entry: Any) -> Any:
    match entry:
        case OldPost():
            return entry.text
        case Place():
            return entry.kind, entry.where.lower()
    return entry


def _check_size(new: Profile, old: Profile) -> None:
    """Only for what is saved now: a file with more in it must still open, and can get smaller."""
    for name, longest in MAX_LINE.items():
        added = set(getattr(new, name)) - set(getattr(old, name))
        if any(len(line) > longest for line in added):
            raise WrongProfile(f"Use at most {longest} characters in one line")
    known = {p.text for p in old.posts}
    if any(len(p.text) > MAX_POST and p.text not in known for p in new.posts):
        raise WrongProfile(f"A post can have at most {MAX_POST:,} characters")
    limits = {
        "topics": (MAX_LINES, f"At most {MAX_LINES} topics can be saved"),
        "rules": (MAX_LINES, f"At most {MAX_LINES} rules can be saved"),
        "places": (MAX_LINES, f"At most {MAX_LINES} places can be saved"),
        "posts": (MAX_POSTS, f"At most {MAX_POSTS} old posts can be saved"),
        "samples": (MAX_VOICE, f"Choose at most {MAX_VOICE} posts to sound like"),
    }
    for name, (most, problem) in limits.items():
        if len(getattr(new, name)) > max(most, len(getattr(old, name))):
            raise WrongProfile(problem)


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    if first["type"] == "value_error":
        return str(first["ctx"]["error"])
    return f"{'.'.join(map(str, first['loc']))}: {first['msg']}"


def save_profile(path: Path, profile: Profile) -> None:
    """All or nothing: a half written list would no longer protect the names."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = path.with_name(f"{path.name}.new")
    new.unlink(missing_ok=True)
    new.touch(mode=0o600)
    new.write_text(json.dumps(profile.model_dump(), indent=2, ensure_ascii=False) + "\n", "utf-8")
    new.replace(path)


def find_names(text: str, names: Iterable[str]) -> list[str]:
    """The names that appear in the text. No model is asked."""
    text = _plain(unquote(text))  # an address can hold "acme%20corp"
    return [name for name in names if (find := _pattern(name)) and find.search(text)]


def _pattern(name: str) -> re.Pattern[str] | None:
    words = [w for w in re.split(rf"[\s_'.{_BREAK}-]+", _plain(name)) if w]
    if not words:
        return None
    # "Acme Corp" is also written as acme-corp, acme_corp and #AcmeCorp
    spelled = (f"{_BREAK}?".join(map(re.escape, word)) for word in words)
    joined = rf"[\s_+'.{_BREAK}-]*".join(spelled)
    many = "s?" if len(name) > 3 and name[-1].isalpha() else ""  # "two Acmes"
    return re.compile(rf"(?<![^\W_]){joined}{many}(?![^\W_])")


def _plain(text: str) -> str:
    """Small letters without accents, with a sign where a new word begins inside a word."""
    text = _UNSEEN.sub("", unicodedata.normalize("NFKC", text)).translate(_APOSTROPHES)
    text = _NEW_WORD.sub(_BREAK, text)
    parts = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in parts if unicodedata.category(c) != "Mn")
