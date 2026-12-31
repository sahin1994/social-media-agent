import json

import pytest
from test_graph import FACT, OPENINGS, STUDY, Brain, build  # noqa: F401

from social_agent import cli
from social_agent.model import ModelUnavailable
from social_agent.suggest import Changes, NewSentence, Versions


@pytest.fixture
def person(build, tmp_path, monkeypatch, capsys):  # noqa: F811
    """Types the given lines, one after the other, and sees what is printed."""
    monkeypatch.setenv("SOCIAL_AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(cli.searxng, "is_running", lambda: False)

    def run(*words, typed=(), brain=None):
        lines = iter(typed)

        def answer(question=""):
            print(question)
            try:
                return next(lines)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(cli, "build_agent", lambda _: build(brain or Brain()))
        code = cli.main(words)
        shown = capsys.readouterr()
        return code, shown.out + shown.err

    return run


START = ("new", "Agents repeat fixes", "--link", STUDY)
SAID = ["I saw it last week.", ""]


def test_from_an_idea_to_an_approved_post(person):
    code, shown = person(*START, typed=[*SAID, "a"])
    assert code == 0
    assert "Did you see it?" in shown
    assert f"Supported: {FACT}" in shown
    assert f"- {STUDY.removeprefix('https://')}: {STUDY}" in shown
    assert "Approved." in shown
    assert "approved" in person("runs")[1]


def test_leaving_keeps_everything_and_continue_asks_again(person):
    _, shown = person(*START)
    assert "social-agent continue 1" in shown
    _, shown = person("continue", typed=SAID)
    assert FACT in shown


def test_a_decision_that_cannot_be_used_is_explained_and_asked_again(person):
    typed = [*SAID, "what?", "o 9", "s 3 magic", "a"]
    _, shown = person(*START, typed=typed)
    assert "write claim 3 so that it matches its source" in shown  # the help
    assert "There is no opening 9" in shown
    assert "This claim needs nothing" in shown
    assert "Approved." in shown


def test_settling_with_a_reason_of_several_words(person):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    typed = [*SAID, "s 3 checked I read the whole report", "a"]
    _, shown = person(*START, typed=typed, brain=brain)
    assert "you checked it" in shown
    assert "I read the whole report" in shown
    assert "Approved." in shown


NEW = "In a study, 62% of failed runs had the same fix again."


def with_versions(*versions):
    brain = Brain()
    brain.versions = lambda _: Versions(versions=list(versions))
    return brain


def test_a_suggestion_is_shown_checked_and_taken(person):
    worse = NEW.replace("62", "70")
    typed = [*SAID, "change 3 use other words", "1", "u", "r", "versions"]
    _, shown = person(*START, typed=typed, brain=with_versions(NEW, worse))
    assert f"1  Fits: {NEW}" in shown
    assert f"2  Look at it: {worse}" in shown
    assert "Nobody gave this number: 70%" in shown
    assert f"Supported: {NEW}" in shown
    assert "* 2  from 1  Changed as you asked: use other words" in shown


def test_enter_keeps_the_own_sentence(person):
    typed = [*SAID, "plainer 3", ""]
    _, shown = person(*START, typed=typed, brain=with_versions(NEW))
    assert "Yours stays." in shown
    assert f"Supported: {NEW}" not in shown


@pytest.mark.parametrize("wrong", ["3", "x", "1 9"])
def test_a_wrong_number_is_asked_again(person, wrong):
    typed = [*SAID, "change 3 use other words", wrong, "1"]
    _, shown = person(*START, typed=typed, brain=with_versions(NEW))
    assert "Type a number from 1 to 1" in shown
    assert f"Supported: {NEW}" in shown


def test_the_changes_of_the_whole_post_can_be_taken_together(person):
    brain = Brain()
    new = [NewSentence(number=1, text="Fixes return."), NewSentence(number=2, text="")]
    brain.changes = lambda _: Changes(changes=new)
    _, shown = person(*START, typed=[*SAID, "change use fewer words", "1, 2"], brain=brain)
    assert "2  Look at it: (take it out)" in shown
    assert f"Fixes return.\n\n{FACT}\n" in shown


def test_a_suggestion_that_cannot_be_made_is_explained(person):
    _, shown = person(*START, typed=[*SAID, "source 3", "view 9 because I say so"])
    assert "This cannot be done with this sentence" in shown
    assert "There is no such sentence" in shown


def test_the_reason_for_a_view_is_passed_on(person):
    brain = Brain(body="I saw it last week.\n\nIn a test, 71% of people agreed.")
    asked = []

    def versions(prompt):
        asked.append(prompt)
        return Versions(versions=["I think people agree on this."])

    brain.versions = versions
    person(*START, typed=[*SAID, "view 3 because I asked around"], brain=brain)
    assert "I asked around" in asked[0]
    assert "because I asked around" not in asked[0]


def test_an_older_version_comes_back(person):
    _, shown = person(*START, typed=[*SAID, "o 2", "restore 1", "restore 9"])
    assert shown.rstrip().count(f"{OPENINGS[0]}\n\nI saw") == 3  # first, back, asked again
    assert "There is no such version" in shown


def test_editing_uses_the_persons_editor(person, monkeypatch, tmp_path):
    def editor(words, **_):
        assert words[0] == "myeditor"
        assert str(tmp_path) in words[-1]
        with open(words[-1], "a") as f:
            f.write(" I like it.")

    monkeypatch.setenv("EDITOR", "myeditor")
    monkeypatch.setattr(cli.subprocess, "run", editor)
    _, shown = person(*START, typed=[*SAID, "e"])
    assert "I like it." in shown


def test_a_missing_model_is_explained(person):
    brain = Brain()
    brain.fail_at = 1
    code, shown = person(*START, brain=brain)
    assert code == 0
    assert "Stopped: Is Ollama running?" in shown
    assert "social-agent continue 1" in shown
    assert isinstance(ModelUnavailable("x"), Exception)


def test_steps_show_what_was_sent_and_one_step_in_full(person):
    person(*START, typed=SAID)
    _, shown = person("steps", "1")
    assert f"sent to example.com: {STUDY}" in shown
    _, shown = person("steps", "1", "1")
    assert json.loads(shown)["name"] == "Open pages"
    assert person("steps", "1", "99")[0] == 1


def test_delete_asks_first(person):
    person(*START)
    person("delete", "1", typed=["n"])
    assert "Agents repeat fixes" in person("runs")[1]
    person("delete", "1", typed=["y"])
    assert "Agents repeat fixes" not in person("runs")[1]


@pytest.mark.parametrize(
    "words", [("show", "7"), ("steps", "7"), ("continue", "7"), ("continue",), ("new", " ")]
)
def test_what_does_not_exist_is_said_plainly(person, words):
    code, shown = person(*words)
    assert code == 1
    assert "Traceback" not in shown
    assert shown.strip()


def test_the_profile_is_created_once_and_a_broken_one_is_reported(person, tmp_path):
    assert "0 private names" in person("profile")[1]
    (tmp_path / "profile.json").write_text('{"never_mention": ["Acme"]}')
    assert "1 private names" in person("profile")[1]
    (tmp_path / "profile.json").write_text("{")
    assert person("profile")[0] == 1


def test_a_claim_shows_two_quotes_of_each_source_and_counts_the_rest(capsys):
    quotes = [{"text": f"{s} {i}", "source_id": s, "page": None} for s in "ab" for i in range(4)]
    claim = {"kind": "fact", "result": "Supported", "settled": "", "reason": "", "note": ""}
    cli._show_claim(1, {**claim, "text": "X", "quotes": quotes}, {"a": "A", "b": "B"})
    shown = capsys.readouterr().out
    assert [t in shown for t in ('"a 1"', '"a 2"', '"b 0"', '"b 2"')] == [True, False, True, False]
    assert "and 4 more" in shown


def test_another_opening_is_offered(person):
    _, shown = person(*START, typed=[*SAID, "o 2"])
    assert f"{OPENINGS[1]}\n\nI saw it last week." in shown


def test_an_answer_is_kept_when_the_person_leaves_before_the_last_question(person):
    person(*START, typed=["I saw it last week."])
    _, shown = person("continue", typed=[""])
    assert "I saw it last week." in shown
    assert FACT in shown


def test_a_missing_editor_is_explained(person, monkeypatch):
    monkeypatch.setenv("EDITOR", "no-such-editor --wait")
    code, shown = person(*START, typed=[*SAID, "e", "a"])
    assert code == 0
    assert "no-such-editor" in shown
    assert "Approved." in shown


def test_ctrl_c_anywhere_ends_without_a_traceback(person, monkeypatch):
    def stop(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.searxng, "start", stop)
    assert person("search", "start")[0] == 130


def test_an_answer_the_browser_left_empty_is_asked_again(person, build):  # noqa: F811
    person(*START)
    build(Brain()).store.keep_answers("1", ["", "It hurts."])
    _, shown = person("continue", typed=["I saw it last week."])
    assert "It hurts." in shown
    assert build(Brain()).look("1")["answers"] == ["I saw it last week.", "It hurts."]
