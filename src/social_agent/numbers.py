"""Find the numbers in a text, and tell which numbers of a claim a quote does not contain."""

import re
from dataclasses import dataclass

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
_SCALES = {
    "hundred": 2,
    "thousand": 3,
    "million": 6,
    "billion": 9,
    "trillion": 12,
    "k": 3,
    "m": 6,
    "b": 9,
    "bn": 9,
}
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
_FIND = re.compile(
    rf"""
    (?P<power>{_POWER})
  | (?P<skip>{_SKIP})
  | \b(?P<twice>twice)\b
  | (?P<about>(?:\b(?:about|around|roughly|approximately|nearly|almost|over|some|under
        |(?:more|less|fewer)\s+than|at\s+least)\s+|~\s*)(?!{_POWER}))?
    (?P<money>[$€£]\s?)?
    (?: (?<![\w.])(?<![A-Za-z]-)(?P<digits>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)
        (?!\d|\.\d|e[-+]?\d|(?:st|nd|rd|th|[DGo])\b)
      | \b(?P<word>{_WORD})(?=\b|fold) )
    (?P<scale>(?:\s+(?:hundred|thousand|million|billion|trillion)\b)+|(?:[kKmMbB]|[bB]n)\b)?
    (?: (?P<points>\s*(?:percentage|%)[\s-]+points?\b)
      | (?P<percent>\s*%|\s+per\s?cent\b)
      | (?P<times>\s?[x×](?!\w|\s*\d)|[\s-]?fold\b|\s+times\s+(?={_COMPARED}))
      | (?P<dollars>\s+dollars\b) )?
    """,
    re.VERBOSE | re.IGNORECASE,
)
_RANGE = re.compile(r"\s*(?:[-–—]|to)\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    """`decimals` says how exact it is: 61.7 has 1, and 1.2 million has -5."""

    value: float
    unit: str  # "", "%", "pp" (percentage points), "x" (times as much) or a currency sign
    decimals: int
    text: str
    is_power: bool = False


def _read(m: re.Match[str]) -> Number:
    text = m[0].strip()
    if m["power"]:
        return Number(0, "", 0, text, is_power=True)
    if m["twice"]:
        return Number(2, "x", 0, text)

    if m["word"]:
        value, decimals = float(sum(_WORDS[w] for w in m["word"].lower().split("-"))), 0
    else:
        digits = m["digits"].replace(",", "")
        value, decimals = float(digits), len(digits.partition(".")[2])
        if m["about"] and not decimals and value:  # "about 1,200" is not an exact count
            decimals = len(digits.rstrip("0")) - len(digits)
    for scale in (m["scale"] or "").lower().split():
        value, decimals = value * 10 ** _SCALES[scale], decimals - _SCALES[scale]

    if m["points"]:
        unit = "pp"
    elif m["percent"]:
        unit = "%"
    elif m["times"]:
        unit = "x"
    else:
        unit = (m["money"] or "").strip() or ("$" if m["dollars"] else "")
    return Number(value, unit, decimals, text)


def find_numbers(text: str) -> list[Number]:
    found: list[Number] = []
    end = -1  # where the last number stopped
    for m in _FIND.finditer(text):
        # A plain "one" is rarely a count ("one new study"), so it needs a scale or a unit
        plain_one = (m["word"] or "").lower() == "one" and not (
            m["scale"] or m["percent"] or m["points"] or m["times"] or m["dollars"]
        )
        if m["skip"] or plain_one:
            continue
        number = _read(m)
        # In "10-20%" the first number is a percentage too
        if found and not found[-1].unit and number.unit in ("%", "pp"):
            first = found[-1]
            if _RANGE.fullmatch(text, end, m.start()):
                found[-1] = Number(first.value, number.unit, first.decimals, first.text)
        found.append(number)
        end = m.end()
    return found


def _same(claimed: Number, source: Number) -> bool:
    if claimed.is_power or source.is_power or claimed.unit != source.unit:
        return False
    gap = abs(claimed.value - source.value)
    if gap > 0.5 * 10**-claimed.decimals * (1 + 1e-9):
        return False
    # A round number such as "1 million" must also be close to the real one
    return claimed.decimals >= 0 or gap <= 0.05 * source.value


def missing_numbers(claim: str, quote: str) -> list[Number]:
    """The numbers of the claim that the quote does not contain, allowing for rounding."""
    in_quote = find_numbers(quote)
    return [n for n in find_numbers(claim) if not any(_same(n, q) for q in in_quote)]
