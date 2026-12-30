import json

import pytest

from social_agent.profile import Profile, ProfileError, find_names, load_profile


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
