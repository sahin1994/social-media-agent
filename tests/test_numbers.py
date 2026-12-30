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
        ("the same mistake eleven times", 11, ""),
        ("twenty-five people", 25, ""),
        ("30ms delay", 30, ""),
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
    ],
)
def test_ignores_names_and_references(text):
    assert find_numbers(text) == []


def test_a_range_shares_its_unit():
    assert [(n.value, n.unit) for n in find_numbers("10-20% of runs")] == [(10, "%"), (20, "%")]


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
    ],
)
def test_compares_numbers(claim, quote, missing):
    assert len(missing_numbers(claim, quote)) == missing
