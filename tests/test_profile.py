import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from social_agent.profile import (
    OldPost,
    Place,
    Profile,
    ProfileError,
    WrongProfile,
    change_profile,
    find_names,
    load_profile,
)


@pytest.mark.parametrize(
    "text",
    [
        "We did this for Acme Corp.",
        "ACME CORP",
        "Acme Corp's data",
        "acme-corp",
        "#AcmeCorp",
        "Acme  Corp",
        "Acme\nCorp",
        "https://x.com/acme_corp/jobs",
        "Acme\u00a0Corp",
        "_Acme Corp_",
        "https://x.com/?q=acme%20corp",
        "https://x.com/?q=acme+corp",
        "Ac\u00adme\u200b Corp",  # signs that cannot be seen
    ],
)
def test_finds_a_name_however_it_is_written(text):
    assert find_names(text, ["Acme Corp"]) == ["Acme Corp"]


@pytest.mark.parametrize(
    ("text", "name"),
    [("Acme Corporation", "Acme Corp"), ("an annual report", "Ann"), ("", "Ann"), ("text", " ")],
)
def test_does_not_find_a_name_inside_another_word(text, name):
    assert find_names(text, [name]) == []


def test_names_with_signs_and_accents():
    assert find_names("we use C++ and CAFÉ NOIR", ["C++", "Café Noir", "a.b"]) == [
        "C++",
        "Café Noir",
    ]
    assert find_names("Cafe\u0301 Noir", ["Café Noir"]) == ["Café Noir"]
    assert find_names("AT&T's network", ["AT&T"]) == ["AT&T"]


def test_a_missing_profile_is_empty(tmp_path):
    assert load_profile(tmp_path / "profile.json") == Profile()


def test_reads_a_profile(tmp_path):
    file = tmp_path / "profile.json"
    file.write_text(json.dumps({"rules": ["No emojis"], "never_mention": ["Acme"]}))
    assert load_profile(file).never_mention == ["Acme"]


@pytest.mark.parametrize(
    "content", ["{", '{"never_mention": "Acme"}', '{"never_mentoin": ["Acme"]}']
)
def test_a_broken_profile_stops_the_program(tmp_path, content):
    # An empty list instead would let every name through
    file = tmp_path / "profile.json"
    file.write_text(content)
    with pytest.raises(ProfileError, match=r"profile\.json"):
        load_profile(file)


def test_only_the_ticked_posts_set_the_voice():
    profile = Profile(posts=[OldPost(text="One", voice=True), OldPost(text="Two")])
    assert profile.samples == ["One"]


def test_old_posts_are_saved_in_normal_letters():
    # On LinkedIn bold text is made of special signs, which a model reads badly
    bold = "𝗧𝗵𝗲 𝗦𝗵𝗼𝗿𝘁𝗰𝘂𝘁\u200b\r\n\r\n\r\n\r\n→ One… step  "
    assert OldPost(text=bold).text == "The Shortcut\n\n→ One… step"


def test_empty_and_double_entries_are_dropped():
    profile = Profile(
        topics=[" AI agents ", "", "ai agents"],
        rules=["No emojis", "No emojis"],
        posts=[OldPost(text="One"), OldPost(text=" "), OldPost(text="One", voice=True)],
        places=[Place(kind="papers", where="cs.AI"), Place(kind="papers", where="cs.AI")],
    )
    assert (profile.topics, profile.rules) == (["AI agents"], ["No emojis"])
    assert profile.posts == [OldPost(text="One", voice=True)]
    assert len(profile.places) == 1


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"posts": [{"text": str(i), "voice": True} for i in range(4)]}, "at most 3"),
        ({"topics": ["x" * 101]}, "100 characters"),
        ({"rules": [str(i) for i in range(21)]}, "20"),
        ({"posts": [{"text": "x" * 10_001}]}, "10,000 characters"),
        ({"posts": [{"text": "x", "day": "May"}]}, "2026-05-31"),
        ({"topcis": []}, "topcis"),
        ({"places": [{"kind": "folder", "where": "/there/is/none"}]}, "There is no such folder"),
    ],
)
def test_a_change_that_cannot_be_used_changes_nothing(tmp_path, changes, problem):
    file = tmp_path / "profile.json"
    change_profile(file, {"topics": ["AI agents"]})
    with pytest.raises(WrongProfile, match=problem):
        change_profile(file, changes)
    assert load_profile(file) == Profile(topics=["AI agents"])


@pytest.mark.parametrize(
    ("kind", "where", "kept"),
    [
        ("news", "simonwillison.net/atom", "https://simonwillison.net/atom"),
        ("papers", "https://arxiv.org/list/cs.AI/recent", "cs.AI"),
        ("papers", "daily", "daily"),
        ("papers", "cs.ai", "cs.AI"),
        ("papers", "math", "math"),
        ("repo", "https://github.com/me/my-repo.git", "me/my-repo"),
        ("repo", "github.com/me/my.repo/tree/main", "me/my.repo"),
        ("repo", "me/my-repo", "me/my-repo"),
    ],
)
def test_places_are_kept_in_one_form(kind, where, kept):
    assert Place(kind=kind, where=where).where == kept


@pytest.mark.parametrize(
    ("kind", "where"),
    [("news", "http://127.0.0.1:8000:1"), ("news", "file:///etc/passwd"), ("news", "two words"),
     ("papers", "agents and tools"), ("papers", "../x"), ("repo", "me"), ("repo", "me/../x"),
     ("repo", "https://gitlab.com/me/x"), ("folder", "notes"), ("folder", "")],
)  # fmt: skip
def test_a_place_that_cannot_be_read_is_refused_at_once(kind, where):
    with pytest.raises(ValueError, match=r"\w"):
        Place(kind=kind, where=where)


def test_a_folder_must_exist_when_it_is_added_but_may_go_away_later(tmp_path):
    file, folder = tmp_path / "profile.json", tmp_path / "notes"
    folder.mkdir()
    change_profile(file, {"places": [{"kind": "folder", "where": str(folder)}]})
    folder.rmdir()
    [place] = load_profile(file).places  # private names must still be read
    assert place.where == str(folder)


def test_a_change_keeps_what_another_window_just_saved(tmp_path):
    file = tmp_path / "profile.json"
    names = [f"Name {i}" for i in range(12)]

    def save(i):
        change_profile(file, {"topics": [f"Topic {i}"]} if i % 2 else {"never_mention": names})

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(save, range(12)))
    profile = load_profile(file)
    assert (profile.never_mention, len(profile.topics)) == (names, 1)


def test_a_profile_from_before_the_old_posts_still_opens(tmp_path):
    file = tmp_path / "profile.json"
    samples = ["One", "Two", "Three", "Four" * 3000]
    rules = [f"Rule {i}" for i in range(25)]
    file.write_text(json.dumps({"rules": rules, "samples": samples, "never_mention": ["Acme"]}))
    profile = load_profile(file)
    assert profile.never_mention == ["Acme"]
    assert [p.text for p in profile.posts] == samples
    assert profile.samples == samples[:3]
    # Too long a list can be made shorter, and everything else can still be changed
    assert change_profile(file, {"topics": ["AI agents"], "rules": rules[1:]}).topics
    with pytest.raises(WrongProfile, match="20"):
        change_profile(file, {"rules": rules})
    assert "samples" not in json.loads(file.read_text())


def test_two_windows_both_keep_their_change(tmp_path):
    file = tmp_path / "profile.json"
    posts = [{"text": "One", "voice": True}, {"text": "Two"}]
    was = {"never_mention": ["Acme", "Old"], "posts": posts}
    change_profile(file, was)
    change_profile(file, {"never_mention": ["Acme", "Beta"]}, was)
    change_profile(file, {"posts": [posts[0], {"text": "Two", "voice": True}]}, was)
    # This window does not know of the changes above
    new = [{"text": "Three"}, {"text": "One"}, posts[1]]
    profile = change_profile(file, {"never_mention": ["Acme", "Old", "Gamma"], "posts": new}, was)
    assert profile.never_mention == ["Acme", "Gamma", "Beta"]
    assert [(p.text, p.voice) for p in profile.posts] == [
        ("Three", False), ("One", False), ("Two", True),
    ]  # fmt: skip


def test_two_spellings_of_a_private_name_are_both_kept():
    # Capitals show where a word begins, so the second one also finds "Acme Corp"
    names = Profile(never_mention=["acmecorp", "AcmeCorp", "AcmeCorp "]).never_mention
    assert names == ["acmecorp", "AcmeCorp"]
    assert find_names("Acme Corp", names) == ["AcmeCorp"]


def test_the_folder_of_an_unknown_person_is_refused():
    with pytest.raises(ValueError, match="whole path"):
        Place(kind="folder", where="~nobody-has-this-name/notes")
