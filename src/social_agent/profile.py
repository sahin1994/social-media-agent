"""What the person told the agent about themselves, and the names that must stay private."""

import json
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import unquote

from pydantic import BaseModel, ConfigDict, ValidationError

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


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled "never_mention" must not pass

    rules: list[str] = []
    samples: list[str] = []
    never_mention: list[str] = []


def load_profile(path: Path) -> Profile:
    if not path.exists():
        return Profile()
    try:
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ValidationError) as e:
        raise ProfileError(f"{path} could not be read: {e}") from e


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
