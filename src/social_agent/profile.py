"""What the person told the agent about themselves, and the names that must stay private."""

import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import unquote

from pydantic import BaseModel, ConfigDict, ValidationError

_UNSEEN = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")  # signs with no width


class ProfileError(Exception):
    """The profile could not be read, so nobody knows which names are private."""


class PrivateName(Exception):
    def __init__(self, names: list[str]):
        super().__init__(f"It contains a private name: {', '.join(names)}")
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


def find_names(text: str, names: Iterable[str]) -> list[str]:
    """The names that appear in the text. No model is asked."""
    text = _plain(unquote(text))  # an address can hold "acme%20corp"
    return [name for name in names if (find := _pattern(name)) and find.search(text)]


def _pattern(name: str) -> re.Pattern[str] | None:
    words = _plain(name).split()
    if not words:
        return None
    # "Acme Corp" is also written as acme-corp, acme_corp and #AcmeCorp
    joined = r"[\s_+-]*".join(map(re.escape, words))
    return re.compile(rf"(?<![^\W_]){joined}(?![^\W_])")


def _plain(text: str) -> str:
    return _UNSEEN.sub("", unicodedata.normalize("NFKC", text)).casefold()
