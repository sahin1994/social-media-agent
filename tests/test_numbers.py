import pytest

from social_agent.numbers import find_numbers, missing_numbers


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("1,214 agent runs", 1214, ""),
        ("62% of runs", 62, "%"),
        ("62 percent", 62, "%"),
        ("up 5 percentage points", 5, "pp"),
        ("$1.2 million", 1_200_000, "$"),
        ("$1.2M", 1_200_000, "$"),
        ("1.2 million dollars", 1_200_000, "$"),
        ("two hundred thousand users", 200_000, ""),
        ("three times faster", 3, "x"),
        ("twice as fast", 2, "x"),
        ("a threefold rise", 3, "x"),
        ("400x cheaper", 400, "x"),
        ("eleven mistakes", 11, ""),
        ("the same mistake eleven times", 11, "times"),
        ("twenty-five people", 25, ""),
        ("30ms delay", 30, "ms"),
        ("a 30-second delay", 30, "s"),
        ("16 GB of memory", 16, "GB"),
        ("a million users", 1_000_000, ""),
        ("two dozen people", 24, ""),
        ("62-percent of runs", 62, "%"),
        ("half of the runs", 50, "%"),
        ("cut by a third.", 100 / 3, "%"),
        ("three quarters of the runs", 75, "%"),
        ("half a million users", 500_000, ""),
        ("revenue doubled", 2, "x"),
        ("it halves the cost", 50, "%"),
    ],
)
def test_finds_a_number(text, value, unit):
    [n] = find_numbers(text)
    assert (n.value, n.unit) == (pytest.approx(value), unit)


@pytest.mark.parametrize(
    "text",
    ["3.3 · 10^18", "3.3 × 10¹⁸", "3.3 · 1018", "about 3.3e18", "over 3.3 · 10^18", "2^40 steps"],
)
def test_marks_powers(text):
    [n] = find_numbers(text)
    assert n.is_power


@pytest.mark.parametrize(
    "text",
    [
        "GPT-4 did well",
        "Qwen3.5 did well",
        "section 4.2 of the paper",
        "shown in Table 3",
        "[39]",
        "[3, 12]",
        "One new study",
        "the 2nd run",
        "version 2.1.0",
        "the first half of the year",
        "a third party tool",
        "an hour and a half",
        "please double-check it",
    ],
)
def test_ignores_names_and_references(text):
    assert find_numbers(text) == []


@pytest.mark.parametrize(
    ("text", "values", "unit"),
    [
        ("10-20% of runs", [10, 20], "%"),
        ("between 30 and 40 percent", [30, 40], "%"),
        ("$2-3 million", [2_000_000, 3_000_000], "$"),
        ("5 to 10 days", [5, 10], "day"),
    ],
)
def test_a_range_shares_its_unit_and_scale(text, values, unit):
    assert [(n.value, n.unit) for n in find_numbers(text)] == [(v, unit) for v in values]


def test_two_numbers_joined_by_and_stay_apart():
    assert [n.unit for n in find_numbers("In 9 projects and 62% of runs")] == ["", "%"]


@pytest.mark.parametrize(
    ("claim", "quote", "missing"),
    [
        ("62% of runs", "62% of failed runs", 0),
        ("about 62% of runs", "61.7% of runs", 0),  # the claim rounds the source
        ("61.7% of runs", "62% of runs", 1),  # the source is less exact than the claim
        ("62% of runs", "62 runs", 1),
        ("up 5%", "up 5 percentage points", 1),
        ("$1.2 million", "$1.2 billion", 1),
        ("$1.2 million", "$1,214,000", 0),
        ("$1 million", "$1.4 million", 1),  # rounds to it, but too far away to say so
        ("1,214 runs", "1214 runs", 0),
        ("1,200 runs", "1,214 runs", 1),  # reads as an exact count
        ("more than 1,200 runs", "1,214 runs", 0),
        ("four projects", "4 projects", 0),
        ("3.3 · 10^18 steps", "3.3 · 10^18 steps", 1),  # never matched by code
        ("30 milliseconds", "30 seconds", 1),
        ("16 GB", "16 MB", 1),
        ("15 months", "15 consecutive months", 0),
        ("a million users", "a billion users", 1),
        ("half of the runs", "a third of the runs", 1),
        ("half of the runs", "50% of the runs", 0),
        ("revenue doubled", "revenue rose by 5%", 1),
        ("revenue doubled", "1.6 times higher revenue", 1),
        ("more than 60% failed", "58% failed", 1),
        ("under 2%", "1.96%", 0),
        ("under 2%", "2.1%", 1),
        ("100% uptime", "99.6% uptime", 1),
        ("0% of runs failed", "0.4% of runs failed", 1),
        ("10,000 times", "10,000x", 0),
    ],
)
def test_compares_numbers(claim, quote, missing):
    assert len(missing_numbers(claim, quote)) == missing
