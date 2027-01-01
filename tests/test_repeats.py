import pytest

from social_agent.repeats import ALIKE, find_repeats, likeness

POSTS = [
    "I ran the same agent on ten old tickets. It closed four of them. A benchmark would call that "
    "a bad score, but the other six needed knowledge that stands in no file.",
    "Our agent called the right tool with the wrong date. The description of the tool was vague. "
    "We wrote it like a job posting, and the agent stopped guessing.",
    "We moved a small app from Postgres to one SQLite file. Backups are now a copy of a file.",
    "Agents need memory. Most of them need less of it than people think.",
]


@pytest.mark.parametrize(
    ("idea", "post"),
    [
        ("Vague tool descriptions make agents guess", 1),
        ("Benchmark scores say little about old tickets", 0),
        ("SQLite instead of Postgres for small apps", 2),
        ("How much memory do agents need?", 3),
    ],
)
def test_finds_the_same_point_in_other_words(idea, post):
    like = likeness(idea, POSTS)
    assert like[post] == max(like) >= ALIKE


@pytest.mark.parametrize(
    "idea",
    ["Agents and prompt injection", "Agents", "A new model for robots", "", "What is it about?"],
)
def test_stays_quiet_about_another_point(idea):
    assert max(likeness(idea, POSTS)) < ALIKE


def test_without_old_posts_there_is_nothing_to_compare():
    assert likeness("Agents repeat fixes", []) == []


def test_names_the_old_posts_the_closest_first():
    found = find_repeats("Vague tool descriptions make agents guess", POSTS)
    assert found[0] == POSTS[1]
    assert len(found) <= 3
    assert find_repeats("A new model for robots", POSTS) == []
