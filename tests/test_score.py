import json

import pytest
from helpers import source

from evals.claims import Claim, Label
from evals.run_claims import load_results, run
from evals.score import Score, numbers_only, passed, score
from social_agent.check import Findings, Verdict
from social_agent.model import ModelUnavailable

CLAIMS = [Claim(id=f"c{i}", text=f"The study followed {i} runs", source_id="s") for i in range(10)]
STUDY = source("The study followed 5 runs.")


@pytest.mark.parametrize(("wrong", "true", "ok"), [(1, 16, True), (2, 20, False), (0, 15, False)])
def test_first_set_pass_mark(wrong, true, ok):
    assert passed(Score(wrong, 30, true, 20, 0), "first") is ok


@pytest.mark.parametrize(("wrong", "true", "ok"), [(3, 32, True), (4, 40, False), (0, 31, False)])
def test_hidden_set_pass_mark(wrong, true, ok):
    assert passed(Score(wrong, 60, true, 40, 0), "hidden") is ok


def test_only_supported_counts_as_shown_supported():
    s = score(
        {"a": Verdict.NOT_FOUND, "b": Verdict.COULDNT_CHECK, "c": Verdict.SUPPORTED},
        {"a": Label.supported, "b": Label.wrong_number, "c": Label.wrong_meaning},
    )
    assert s == Score(
        wrong_shown_supported=1, wrong_total=2, true_shown_supported=0, true_total=1, unsure=1
    )


def test_a_missing_result_is_an_error_not_a_zero():
    with pytest.raises(ValueError, match="no result for b"):
        score({"a": Verdict.SUPPORTED}, {"a": Label.supported, "b": Label.supported})


def test_numbers_only_is_the_simple_method_to_beat():
    assert numbers_only("The study followed 5 runs", STUDY) == Verdict.SUPPORTED
    assert numbers_only("The study followed 7 runs", STUDY) == Verdict.DOESNT_MATCH
    assert numbers_only("Llamas sleep", STUDY) == Verdict.NOT_FOUND


class Counting:
    name = "counting"

    def __init__(self, stops_after=99):
        self.calls, self.stops_after = 0, stops_after

    def ask(self, prompt, answer):
        self.calls += 1
        if self.calls > self.stops_after:
            raise ModelUnavailable("Is Ollama running?")
        return Findings(findings=[])


def test_a_stopped_run_carries_on(tmp_path):
    file = tmp_path / "r.jsonl"
    with pytest.raises(ModelUnavailable):
        run(CLAIMS, Counting(stops_after=3), lambda _: STUDY, file)
    assert len(load_results(file)) == 3
    model = Counting()
    run(CLAIMS, model, lambda _: STUDY, file)
    assert model.calls == len(CLAIMS) - 3
    assert set(load_results(file)) == {c.id for c in CLAIMS}


def test_a_changed_claim_is_checked_again(tmp_path):
    file = tmp_path / "r.jsonl"
    run(CLAIMS[:2], Counting(), lambda _: STUDY, file)
    model = Counting()
    new = Claim(id="c1", text="The study followed 99 runs", source_id="s")
    run([CLAIMS[0], new], model, lambda _: STUDY, file)
    assert model.calls == 1
    assert load_results(file)["c1"]["claim"] == new.text


def test_a_result_keeps_what_is_needed_to_look_into_it(tmp_path):
    run(CLAIMS[:1], Counting(), lambda _: STUDY, tmp_path / "r.jsonl")
    saved = json.loads((tmp_path / "r.jsonl").read_text())
    assert saved["id"] == "c0"
    assert saved["claim"] == "The study followed 0 runs"
    assert saved["verdict"] == "Not found"
    assert {"reason", "quotes", "seconds"} <= saved.keys()
