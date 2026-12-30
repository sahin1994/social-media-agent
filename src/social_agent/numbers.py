"""Find the numbers in a text, and tell which numbers of a claim a quote does not contain."""

import math
import re
from dataclasses import dataclass, replace

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_WORDS = {w: i for i, w in enumerate(_ONES)} | {w: 20 + 10 * i for i, w in enumerate(_TENS)}
_WORDS |= {"a": 1, "an": 1}  # "a million"
_SCALES = {"dozen": 12, "hundred": 100, "thousand": 10**3, "million": 10**6, "billion": 10**9}
_SCALES |= {"trillion": 10**12, "k": 10**3, "m": 10**6, "b": 10**9, "bn": 10**9}
_MEASURES = {"ms": "ms", "millisecond": "ms", "second": "s", "sec": "s", "minute": "min"}
_MEASURES |= {"min": "min", "hour": "h", "day": "day", "week": "week", "month": "month"}
_MEASURES |= {"year": "year", "kb": "KB", "kib": "KB", "mb": "MB", "mib": "MB", "gb": "GB"}
_MEASURES |= {"gib": "GB", "tb": "TB", "tib": "TB"}
_PARTS = {"half": 50, "third": 100 / 3, "quarter": 25}
_CHANGES = {"twice": (2, "x"), "doubl": (2, "x"), "tripl": (3, "x"), "halv": (50, "%")}
_COMPARED = "as|the|more|less|fewer|faster|slower|higher|lower|larger|smaller|bigger|greater"
_COMPARED += "|longer|shorter|cheaper|better|worse"

# PDFs lose the raised digits, so 10^18 can arrive as "1018" after a times sign.
_POWER = r"""
    (?:\d+(?:\.\d+)?\s*[·×⋅*x]\s*)? 10\s*(?:\^\s*\{?[-−]?\d+\}?|\*\*\s*\d+|[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)
  | \d+(?:\.\d+)?\s*[·×⋅]\s*10[1-9]\d?\b
  | \d+\s*\^\s*\{?[-−]?\d+\}?
  | \d+(?:\.\d+)?[eE][-+]?\d+\b
"""
# Not numbers: references such as [3, 12] and Table 3, and versions such as 2.1.0
_SKIP = r"""
    \[\d+(?:\s*[,–-]\s*\d+)*\]
  | \b(?:section|sections|table|figure|fig\.|chapter|page|appendix|equation|eq\.)\s+\d+(?:\.\d+)*
  | \b\d+(?:\.\d+){2,}
"""
_WORD = rf"(?:{'|'.join(_TENS)})(?:-(?:{'|'.join(_ONES[1:10])}))?|{'|'.join(_ONES)}"
_BIG = "dozen|hundred|thousand|million|billion|trillion"
_FIND = re.compile(
    rf"""
    (?P<power>{_POWER})
  | (?P<skip>{_SKIP})
  | \b(?P<change>twice|doubl(?:e[ds]?|ing)|tripl(?:e[ds]?|ing)|halv(?:e[ds]?|ing))\b
        (?![-\s](?:check|click|blind|quote))
  | (?P<about>(?:\b(?:about|around|roughly|approximately|nearly|almost|some
        |(?P<over>over|above|more\s+than|at\s+least)
        |(?P<under>under|below|(?:less|fewer)\s+than))\s+|~\s*)(?!{_POWER}))?
    (?P<money>[$€£]\s?)?
    (?: (?<![\w.])(?<![A-Za-z]-)(?P<digits>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)
        (?!\d|\.\d|e[-+]?\d|(?:st|nd|rd|th|[DGo])\b)
      | \b(?P<half_a>half\s+an?)(?=\s+(?:{_BIG})\b)
      | \b(?:(?P<count>an?|one|two|three)[\s-])?(?P<part>third|quarter)s?\b
        (?=\s+(?:of|as|more|less|fewer|faster|slower|higher|lower|cheaper)\b|\s*(?:[.,;:]|$))
      | (?<!first\s)(?<!second\s)(?<!other\s)(?<!and\sa\s)\b(?P<half>half)\b
        (?![\s-]+(?:an?\s+|the\s+)?(?:hour|day|week|month|year|time|life|way)\b)
      | \b(?P<word>{_WORD}|an?(?=\s+(?:{_BIG})\b))(?=\b|fold) )
    (?P<scale>(?:\s+(?:{_BIG})\b)+|(?:[kKmMbB]|[bB]n)\b)?
    (?: (?P<points>\s*(?:percentage|%)[\s-]+points?\b)
      | (?P<percent>\s*%|[\s-]+per\s?cent\b)
      | (?P<by>\s?[x×](?!\w|\s*\d)|[\s-]?fold\b|\s+times\s+(?={_COMPARED}))
      | (?P<times>\s+times\b)
      | (?P<dollars>\s+dollars\b)
      | [\s-]?(?P<measure>{"|".join(_MEASURES)})s?\b )?
    """,
    re.VERBOSE | re.IGNORECASE,
)
_RANGE = re.compile(r"\s*(?:[-–—]|to|or)\s*", re.IGNORECASE)
_BETWEEN = re.compile(r"\bbetween\s+$", re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    """`decimals` says how exact it is: 61.7 has 1, and 1.2 million has -5."""

    value: float
    unit: str  # "", "%", "pp" (points), "x" (times as much), "times", a currency or a measure
    decimals: int
    text: str
    scale: int = 1
    bound: int = 0  # 1 for "more than", -1 for "less than"
    is_power: bool = False

    @property
    def is_year(self) -> bool:
        return not self.unit and self.text.isdigit() and 1900 <= self.value <= 2100


def _read(m: re.Match[str]) -> Number:
    text = m[0].strip()
    if m["power"]:
        return Number(0, "", 0, text, is_power=True)
    if m["change"]:
        return next(
            Number(value, unit, 0, text)
            for start, (value, unit) in _CHANGES.items()
            if m["change"].lower().startswith(start)
        )

    decimals = 0
    if part := (m["half"] or m["part"] or "").lower():
        value = _WORDS[(m["count"] or "a").lower()] * _PARTS[part]
        decimals = -1 if m["about"] else 0
    elif m["half_a"]:
        value, decimals = 0.5, 1
    elif m["word"]:
        value = float(sum(_WORDS[w] for w in m["word"].lower().split("-")))
    else:
        digits = m["digits"].replace(",", "")
        value, decimals = float(digits), len(digits.partition(".")[2])
        if m["about"] and not decimals and value:  # "about 1,200" is not an exact count
            decimals = len(digits.rstrip("0")) - len(digits)
    scale = math.prod(_SCALES[w] for w in (m["scale"] or "").lower().split())

    if m["points"]:
        unit = "pp"
    elif m["percent"] or part:
        unit = "%"
    elif m["by"]:
        unit = "x"
    elif m["times"]:
        unit = "times"
    elif m["measure"]:
        unit = _MEASURES[m["measure"].lower()]
    else:
        unit = (m["money"] or "").strip() or ("$" if m["dollars"] else "")
    bound = 1 if m["over"] else -1 if m["under"] else 0
    return _scaled(Number(value, unit, decimals, text, bound=bound), scale)


def _scaled(n: Number, scale: int) -> Number:
    zeros = len(str(scale)) - len(str(scale).rstrip("0"))
    return replace(n, value=n.value * scale, decimals=n.decimals - zeros, scale=scale)


def _share(first: Number, second: Number) -> tuple[Number, Number]:
    """In "10-20%" and "$2-3 million" both numbers have the same unit and scale."""
    if first.scale == 1 and first.value < second.value / second.scale:
        first = _scaled(first, second.scale)
    if not second.unit and first.unit in ("$", "€", "£"):
        second = replace(second, unit=first.unit)
    return replace(first, unit=first.unit or second.unit), second


def find_numbers(text: str) -> list[Number]:
    found: list[Number] = []
    start = end = 0  # where the last number stood
    for m in _FIND.finditer(text):
        # A plain "one" is rarely a count ("one new study"), so it needs a scale or a unit
        if m["skip"] or m[0].strip().lower() == "one":
            continue
        number = _read(m)
        between = text[end : m.start()]
        if found and (
            _RANGE.fullmatch(between)
            or (
                between.strip().lower() == "and"
                and _BETWEEN.search(text[max(0, start - 12) : start])
            )
        ):
            found[-1], number = _share(found[-1], number)
        found.append(number)
        start, end = m.span()
    return found


def _comparable(a: str, b: str) -> bool:
    """A count may leave its unit out: "15 months" and "15 consecutive months"."""
    if "" in (a, b):
        return not a + b or a + b == "times" or a + b in _MEASURES.values()
    return a == b or {a, b} == {"x", "times"}


def _same(claimed: Number, source: Number) -> bool:
    if claimed.is_power or source.is_power or not _comparable(claimed.unit, source.unit):
        return False
    # "More than 60%" is wrong for 58%, and "100%" is wrong for 99.6%
    exact = claimed.unit == "%" and claimed.value == 100
    gap = source.value - claimed.value
    if gap and (exact or gap * claimed.bound < 0):
        return False
    gap = abs(gap)
    if gap > 0.5 * 10**-claimed.decimals * (1 + 1e-9):
        return False
    # A round number must also be close to the real one: 1.6 is not 2, and 1.4 million is not 1
    return gap <= (0.05 if claimed.decimals < 0 else 0.1) * source.value


def missing_numbers(claim: str, quote: str) -> list[Number]:
    """The numbers of the claim that the quote does not contain, allowing for rounding."""
    in_quote = find_numbers(quote)
    return [n for n in find_numbers(claim) if not any(_same(n, q) for q in in_quote)]
