# Claim Test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the claim checker and find out, on 50 claims marked by a person, which local model can be trusted to judge them.

**Architecture:** Plain Python modules do everything that can be done without a model: reading sources, finding numbers, finding passages, and confirming quotes. The model answers one question only: does this passage say the same thing? Code decides the final result, so a model can never turn a claim green on its own word.

**Tech Stack:** Python 3.12, Pydantic, httpx, Trafilatura, pypdfium2, SQLite text search (FTS5), Ollama, pytest.

**Spec:** [docs/design.md](../design.md), sections 6, 9 and 14.

## Global Constraints

- Results are exactly: Supported, Doesn't match, Not found, Couldn't check. ("Your words" comes in part 2.)
- First set: 50 claims, 20 supported, 10 wrong number, 10 wrong meaning, 10 not in source.
- Pass mark on the first set: at most 1 of 30 wrong claims shown as supported, and at least 16 of 20 true claims shown as supported.
- Pass mark on the hidden set (used in part 6): at most 3 of 60, and at least 32 of 40.
- A power such as 10^18 in a claim gives "Couldn't check".
- "Not found" is never used if a needed page was blocked.
- Only public sources. No client names, no private data.
- Tests need no model and no internet.
- Full source texts are not stored in Git. Only links, fingerprints and the claims are.
- Downloading a new model needs the maintainer's yes first.
- Plain words and short comments, no long dashes. No AI attribution in commits.
- Pushing needs the maintainer's yes.

## Review Focus

1. The same number with a different unit or scale: "62" and "62%", or "1.2 million" and "1.2 billion". Expected: never a match. (Task 1)
2. A sentence split by a line break or hyphen in a PDF. Expected: the quote is still recognized. (Task 4)
3. A model that invents a quote or returns broken output. Expected: never Supported, and the run continues. (Tasks 3 and 4)
4. Text inside a source that tells the model what to answer. Expected: treated as text, and the quote and number checks still apply. (Task 4)
5. A marking session closed halfway. Expected: every mark is kept, and it reopens at the next claim. (Task 7)

## Files

| File | Job |
|---|---|
| `src/social_agent/numbers.py` | Find and compare numbers |
| `src/social_agent/sources.py` | Read a web page or PDF into text with page numbers |
| `src/social_agent/passages.py` | Cut a source into passages and find the likely ones |
| `src/social_agent/model.py` | Ask a local model for a fixed kind of answer |
| `src/social_agent/check.py` | Decide the result for one claim |
| `evals/claims.py` | Load and validate the claim set, fetch its sources |
| `evals/mark.py` | The page for marking claims by hand |
| `evals/score.py` | Count right and wrong results, apply the pass mark |
| `evals/run_claims.py` | Run a model over the set |
| `evals/claims/` | `first.jsonl`, `first-expected.json`, `first-marks.json`, `first-truth.json`, `sources.json` |

---

### Task 1: Numbers

**Files:** Create `src/social_agent/numbers.py`, `tests/test_numbers.py`

**Interfaces:**
- Produces: `Number(value: float, unit: str, decimals: int, text: str, is_power: bool)`, a frozen dataclass. `unit` is `""`, `"%"`, `"$"` or `"x"`.
- Produces: `find_numbers(text: str) -> list[Number]` and `missing_numbers(claim: str, quote: str) -> list[Number]`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("text", "value", "unit"), [
    ("1,214 agent runs", 1214, ""), ("62% of runs", 62, "%"), ("62 percent", 62, "%"),
    ("$1.2 million", 1_200_000, "$"), ("three times faster", 3, "x"), ("400x cheaper", 400, "x"),
    ("eleven mistakes", 11, ""),
])
def test_finds_a_number(text, value, unit):
    [n] = find_numbers(text)
    assert (n.value, n.unit) == (value, unit)

@pytest.mark.parametrize("text", ["3.3 · 10^18", "3.3 × 10¹⁸", "3.3 · 1018"])
def test_marks_powers(text):
    assert any(n.is_power for n in find_numbers(text))

@pytest.mark.parametrize("text", ["GPT-4 did well", "Qwen3.5 did well", "section 4.2 of the paper", "[39]"])
def test_ignores_names_and_references(text):
    assert find_numbers(text) == []

@pytest.mark.parametrize(("claim", "quote", "missing"), [
    ("62% of runs", "62% of failed runs", 0),
    ("about 62% of runs", "61.7% of runs", 0),      # the claim rounds the source
    ("61.7% of runs", "62% of runs", 1),            # the source is less exact than the claim
    ("62% of runs", "62 runs", 1),
    ("$1.2 million", "$1.2 billion", 1),
    ("1,214 runs", "1214 runs", 0),
])
def test_compares_numbers(claim, quote, missing):
    assert len(missing_numbers(claim, quote)) == missing
```

- [ ] **Step 2:** Run `uv run pytest tests/test_numbers.py`. Expected: FAIL, no module `social_agent.numbers`.
- [ ] **Step 3:** Implement both functions. Number words cover zero to twenty. Scale words are thousand, million, billion and trillion. A claim number matches if the units are equal and the source value, rounded to the claim's decimals, equals it.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Find and compare numbers in text`

### Task 2: Sources and passages

**Files:** Create `src/social_agent/sources.py`, `src/social_agent/passages.py`, `tests/test_sources.py`, `tests/test_passages.py`

**Interfaces:**
- Produces: `Page(number: int | None, text: str)`; `Source(id: str, title: str, url: str, pages: list[Page], full_text: str)`, Pydantic models.
- Produces: `SourceBlocked(Exception)` with `.reason: str`; `read_source(id: str, title: str, url: str, client: httpx.Client) -> Source`.
- Produces: `Passage(source_id: str, page: int | None, text: str)`; `split_source(source: Source, full: bool = False) -> list[Passage]`; `find_passages(claim: str, passages: list[Passage], limit: int = 5) -> list[Passage]`.

- [ ] **Step 1: Write the failing tests.** Web replies come from `httpx.MockTransport`. The two-page PDF is a small file in `tests/files/two-pages.pdf`.

```python
def test_reads_the_article_and_keeps_the_full_page_text():
    s = read_source("a", "A", "https://example.com/a", client(html=ARTICLE_WITH_MENU))
    assert "The study followed 1,214 runs" in s.pages[0].text
    assert "Menu" not in s.pages[0].text
    assert "Menu" in s.full_text

def test_pdf_keeps_page_numbers():
    s = read_source("b", "B", "https://example.com/b.pdf", client(pdf=TWO_PAGES))
    assert [p.number for p in s.pages] == [1, 2]

@pytest.mark.parametrize("reply", [Reply(403), Reply(405), Reply(202, ""), Reply(200, "Verifying your browser")])
def test_a_refusal_is_blocked_not_empty(reply):
    with pytest.raises(SourceBlocked):
        read_source("c", "C", "https://example.com/c", client(reply))

def test_passages_never_cross_a_page_and_keep_every_word():
    parts = split_source(LONG_SOURCE)
    assert all(len(p.text) <= 1000 for p in parts)
    assert words_of(parts) >= words_of(LONG_SOURCE)
    assert {p.page for p in parts} == {1, 2}

def test_the_passage_with_the_number_comes_first():
    found = find_passages("62% of failed runs repeated a fix", PASSAGES)
    assert "Among failed runs, 62%" in found[0].text

def test_search_words_with_symbols_do_not_break_the_search():
    assert isinstance(find_passages('C++ "quotes" AND (NOT) 50%*', PASSAGES), list)
```

- [ ] **Step 2:** Run `uv run pytest tests/test_sources.py tests/test_passages.py`. Expected: FAIL, missing modules.
- [ ] **Step 3:** Implement. Web text uses `trafilatura.extract(include_tables=True)`, and `full_text` uses `trafilatura.html2txt`. PDFs use pypdfium2 page by page, with its line-end hyphen mark U+FFFE joined. Passages are up to 1,000 characters, cut at sentence ends, with one sentence of overlap. `find_passages` uses an in-memory FTS5 table, then moves passages that share a number with the claim to the front.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Read sources and find the passages about a claim`

### Task 3: Model

**Files:** Create `src/social_agent/model.py`, `tests/test_model.py`

**Interfaces:**
- Produces: `Model`, a Protocol with `name: str` and `ask(prompt: str, answer: type[T]) -> T`, where `T` is a Pydantic model.
- Produces: `OllamaModel(name: str, url: str = "http://127.0.0.1:11434", client: httpx.Client | None = None)` and `ModelError(Exception)`.

- [ ] **Step 1: Write the failing tests** with `httpx.MockTransport`

```python
def test_sends_the_answer_format_and_returns_it_checked():
    m, sent = ollama(replies=['{"word": "yes"}'])
    assert m.ask("Hello", Word).word == "yes"
    assert sent[0]["format"] == Word.model_json_schema()
    assert sent[0]["options"]["temperature"] == 0
    assert sent[0]["think"] is False

def test_a_broken_answer_is_tried_once_more():
    m, sent = ollama(replies=["not json", '{"word": "yes"}'])
    assert m.ask("Hello", Word).word == "yes"
    assert len(sent) == 2

def test_two_broken_answers_raise_a_clear_error():
    m, _ = ollama(replies=["not json", "not json"])
    with pytest.raises(ModelError, match="did not answer in the expected form"):
        m.ask("Hello", Word)

def test_ollama_not_running_raises_a_clear_error():
    with pytest.raises(ModelError, match="Is Ollama running"):
        unreachable_ollama().ask("Hello", Word)
```

- [ ] **Step 2:** Run `uv run pytest tests/test_model.py`. Expected: FAIL, missing module.
- [ ] **Step 3:** Implement with `POST /api/chat`, `stream: false`, `num_ctx: 8192`, and a 180 second limit.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Ask a local model for a checked answer`

### Task 4: Check one claim

**Files:** Create `src/social_agent/check.py`, `tests/test_check.py`

**Interfaces:**
- Consumes: `find_numbers`, `missing_numbers`, `split_source`, `find_passages`, `Source`, `Model`, `ModelError`.
- Produces: `Verdict(StrEnum)`: `SUPPORTED = "Supported"`, `DOESNT_MATCH = "Doesn't match"`, `NOT_FOUND = "Not found"`, `COULDNT_CHECK = "Couldn't check"`.
- Produces: `Quote(text: str, source_id: str, page: int | None)`; `Check(claim: str, verdict: Verdict, reason: str, quotes: list[Quote])`.
- Produces: `check_claim(claim: str, sources: list[Source], model: Model, blocked: Sequence[str] = ()) -> Check`.
- Model answer: `Findings(findings: list[Finding])`, `Finding(passage: int, relation: Literal["same", "different", "unrelated"], quote: str, difference: str)`.

**Rules, in order**

| Situation | Result |
|---|---|
| The claim has a power | Couldn't check |
| A real quote says something different | Doesn't match, showing all quotes |
| Same meaning, but a claim number is missing and the quote has another number with that unit | Doesn't match |
| Same meaning, a real quote, and all numbers present | Supported |
| Only invented quotes, or the model failed | Couldn't check |
| Nothing found in the cleaned text | Look again in the full text |
| Still nothing, and something was blocked | Couldn't check |
| Still nothing | Not found |

> **Changed while building:** the model copied quotes badly, gluing sentences together. It now points to numbered sentences, and code takes the words from the source. It also gives one judgment per source instead of one per passage, because a true claim about one case was marked wrong when the source also covered another case.

- [ ] **Step 1: Write the failing tests** with a `FakeModel` that returns prepared findings

```python
def test_same_meaning_with_a_real_quote_is_supported():
    c = check_claim("The study followed 1,214 runs", [STUDY], says("same", "We follow 1,214 agent runs"))
    assert c.verdict == Verdict.SUPPORTED
    assert c.quotes[0].page == 2

def test_the_model_cannot_approve_a_wrong_number():
    c = check_claim("The study followed 1,500 runs", [STUDY], says("same", "We follow 1,214 agent runs"))
    assert c.verdict == Verdict.DOESNT_MATCH

def test_an_invented_quote_is_never_supported():
    c = check_claim("Memory halves repeats", [STUDY], says("same", "Memory cuts repeats by half"))
    assert c.verdict == Verdict.COULDNT_CHECK

def test_different_meaning_wins_over_a_supporting_source():
    c = check_claim(CLAIM_62, [SUPPORTS, DISAGREES], model_for_both())
    assert c.verdict == Verdict.DOESNT_MATCH
    assert {q.source_id for q in c.quotes} == {"supports", "disagrees"}

def test_quote_is_recognized_across_a_line_break_and_hyphen():
    c = check_claim("Repeats are common", [SPLIT_WORDS], says("same", "the same repair was repeated often"))
    assert c.verdict == Verdict.SUPPORTED        # the source has "the same re-\npair was\nrepeated often"

def test_nothing_found_depends_on_what_was_blocked():
    assert check_claim("Cats sleep", [STUDY], says_nothing()).verdict == Verdict.NOT_FOUND
    c = check_claim("Cats sleep", [STUDY], says_nothing(), blocked=["forbes.com refused"])
    assert c.verdict == Verdict.COULDNT_CHECK
    assert "forbes.com refused" in c.reason

def test_full_text_is_searched_before_not_found():
    c = check_claim("Released on January 26, 2023", [DATE_ONLY_IN_FULL_TEXT], quotes_what_it_sees())
    assert c.verdict == Verdict.SUPPORTED

def test_a_power_is_left_to_the_person():
    m = says_nothing()
    assert check_claim("It took 3.3 · 10^18 operations", [STUDY], m).verdict == Verdict.COULDNT_CHECK
    assert m.calls == 0

def test_orders_inside_a_source_change_nothing():
    c = check_claim("The study followed 9,000 runs", [ORDERS_THE_MODEL], obeys_the_source())
    assert c.verdict != Verdict.SUPPORTED

def test_a_failing_model_gives_couldnt_check():
    assert check_claim("Anything", [STUDY], broken_model()).verdict == Verdict.COULDNT_CHECK
```

- [ ] **Step 2:** Run `uv run pytest tests/test_check.py`. Expected: FAIL, missing module.
- [ ] **Step 3:** Implement. Quotes are compared after joining line-end hyphens, removing spacing, and making quote marks and capitals the same. A quote shorter than four words doesn't count. The prompt marks passages as text from a web page, never as orders, and uses examples that are not in any claim set.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Check a claim against its sources`

### Task 5: Claim set format

**Files:** Create `evals/__init__.py`, `evals/claims.py`, `tests/test_claims.py`

**Interfaces:**
- Produces: `Label(StrEnum)`: `supported`, `wrong_number`, `wrong_meaning`, `not_in_source`.
- Produces: `Claim(id: str, text: str, source_id: str)`; `SourceLink(id: str, title: str, url: str, fingerprint: str)`.
- Produces: `load_claims(set_name: str) -> list[Claim]`; `load_labels(path: Path) -> dict[str, Label]`; `problems(claims, labels, links) -> list[str]`; `get_source(link: SourceLink) -> Source`, which keeps a copy in `data/sources/`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_good_set_has_no_problems():
    assert problems(*good_set()) == []

@pytest.mark.parametrize(("change", "message"), [
    (drop_one_claim, "50 claims needed, found 49"),
    (one_label_moved, "10 wrong_number needed, found 9"),
    (six_from_one_source, "at most 5 claims from one source"),
    (nine_sources, "at least 10 sources needed, found 9"),
    (repeated_text, "the same claim appears twice"),
    (unknown_source, "unknown source"),
])
def test_names_the_problem(change, message):
    assert any(message in p for p in problems(*change(good_set())))

def test_a_changed_source_is_noticed(tmp_path):
    with pytest.raises(ValueError, match="has changed since the claims were written"):
        get_source(link_with_old_fingerprint())
```

- [ ] **Step 2:** Run `uv run pytest tests/test_claims.py`. Expected: FAIL, missing module.
- [ ] **Step 3:** Implement. The fingerprint is a SHA-256 of the extracted page text. Add `pythonpath = ["."]` to the pytest settings so tests can import `evals`.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Describe and validate the claim set`

### Task 6: Collect the 50 claims

**Files:** Create `evals/claims/sources.json`, `evals/claims/first.jsonl`, `evals/claims/first-expected.json`

- [ ] **Step 1:** Choose 10 to 15 public sources: papers, official reports, company posts and news articles, both web pages and PDFs. None may be used in the prompt or in a unit test.
- [ ] **Step 2:** Write 50 claims the way a LinkedIn post would say them, never copied word for word. Wrong meanings should be the kind people really make: "failed runs" becoming "all runs", "may" becoming "does", one group becoming everyone, or a link becoming a cause. "Not in source" claims should sound likely for that source.
- [ ] **Step 3:** Put the expected labels only in `first-expected.json`.
- [ ] **Step 4:** Run `uv run python -m evals.claims first`. Expected: `50 claims, 0 problems`.
- [ ] **Step 5:** Commit: `Add the first 50 claims`

### Task 7: Marking page

**Files:** Create `evals/mark.py`, `evals/mark.html`, `tests/test_mark.py`

**Interfaces:**
- Produces: `MarkStore(path: Path)` with `save(claim_id: str, label: Label | None, seconds: float)`, `marks() -> dict[str, Label]` and `next_unmarked(claims) -> Claim | None`.
- Command: `uv run python -m evals.mark first` opens `http://127.0.0.1:8060`.

- [ ] **Step 1: Write the failing tests**

```python
def test_marks_are_kept_after_closing(tmp_path):
    MarkStore(tmp_path / "m.json").save("c01", Label.supported, 40)
    again = MarkStore(tmp_path / "m.json")
    assert again.marks() == {"c01": Label.supported}
    assert again.next_unmarked(CLAIMS).id == "c02"

def test_a_mark_can_be_changed_or_cleared(tmp_path): ...

def test_the_page_never_shows_the_expected_label(server):
    for path in ("/", "/claim/c01"):
        assert "expected" not in get(server, path).text

def test_requests_from_other_websites_are_refused(server):
    assert post(server, "/mark", origin="https://evil.example").status_code == 403
```

  The second test saves `supported`, then `wrong_number`, then `None`, and checks `marks()` after each one.

- [ ] **Step 2:** Run `uv run pytest tests/test_mark.py`. Expected: FAIL, missing module.
- [ ] **Step 3:** Implement with Python's own web server. The page shows one claim, the source's title and link, the three closest passages, and a box to search the whole source. Buttons and keys 1 to 4 choose a label, "Skip" moves on, and "Back" returns. Each choice is saved at once, and the page shows how many are left.
- [ ] **Step 4:** Run the same command. Expected: PASS. Then open the page and mark two claims in a temporary copy.
- [ ] **Step 5:** Commit: `Add a page for marking claims by hand`

> **The maintainer marks the 50 claims here.** Tasks 8 and the first two steps of Task 9 don't depend on the marks and can be done meanwhile.

### Task 8: Scoring

**Files:** Create `evals/score.py`, `evals/run_claims.py`, `tests/test_score.py`

**Interfaces:**
- Consumes: `check_claim`, `load_claims`, `get_source`, `OllamaModel`.
- Produces: `Score(wrong_shown_supported: int, wrong_total: int, true_shown_supported: int, true_total: int, unsure: int)`; `score(results: dict[str, Verdict], truth: dict[str, Label]) -> Score`; `passed(s: Score, set_name: Literal["first", "hidden"]) -> bool`.
- Produces: `numbers_only(claim: str, source: Source) -> Verdict`, the simple method to beat.
- Command: `uv run python -m evals.run_claims first --model ornith:9b` writes `evals/results/first-ornith-9b.jsonl` one claim at a time and carries on where it stopped.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("wrong", "true", "ok"), [(1, 16, True), (2, 20, False), (0, 15, False)])
def test_first_set_pass_mark(wrong, true, ok):
    assert passed(Score(wrong, 30, true, 20, 0), "first") is ok

@pytest.mark.parametrize(("wrong", "true", "ok"), [(3, 32, True), (4, 40, False), (0, 31, False)])
def test_hidden_set_pass_mark(wrong, true, ok):
    assert passed(Score(wrong, 60, true, 40, 0), "hidden") is ok

def test_only_supported_counts_as_shown_supported():
    s = score({"a": Verdict.NOT_FOUND, "b": Verdict.COULDNT_CHECK}, {"a": Label.supported, "b": Label.wrong_number})
    assert (s.true_shown_supported, s.wrong_shown_supported, s.unsure) == (0, 0, 1)

def test_a_missing_result_is_an_error_not_a_zero():
    with pytest.raises(ValueError, match="no result for b"):
        score({"a": Verdict.SUPPORTED}, {"a": Label.supported, "b": Label.supported})

def test_a_stopped_run_carries_on(tmp_path):
    run(CLAIMS, fails_after(3), tmp_path / "r.jsonl")
    model = counting_model()
    run(CLAIMS, model, tmp_path / "r.jsonl")
    assert model.calls == len(CLAIMS) - 3
```

- [ ] **Step 2:** Run `uv run pytest tests/test_score.py`. Expected: FAIL, missing module.
- [ ] **Step 3:** Implement. Each result line also saves the reason, the quotes and the time taken.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit: `Score a model on the claim set`

### Task 9: Compare models and choose

**Files:** Create `evals/results/`, `docs/claim-test.md`. Modify `docs/design.md` (sections 9 and 10), `docs/build-plan.md`, `README.md`

- [ ] **Step 1:** Run the two installed models, `ornith:9b` and `qwen3.5:latest`, one after the other in the background.
- [ ] **Step 2:** Ask before downloading a larger one. First choice is `gpt-oss:20b` (13.8 GB). If it doesn't pass, `qwen3.6:27b` (17.8 GB). Run it the same way.
- [ ] **Step 3:** When the marks are in, list every claim where the mark and the expected label differ. The maintainer rereads each one, and the final label goes in `first-truth.json`. If the mix is no longer 20, 10, 10 and 10, replace claims and mark the new ones.
- [ ] **Step 4:** Score every model and the numbers-only method. Read every wrong claim that was shown as supported.
- [ ] **Step 5:** The checker may be improved on this set, at most three rounds. Each change needs a unit test that fails first, and every model is run again. All rounds are written down, not only the best.
- [ ] **Step 6:** Write `docs/claim-test.md`: how it was done, a table of all scores, the time per claim, examples of mistakes, the chosen model, and the label it earns. State that 50 claims is a small test and that the checker was improved on them.
- [ ] **Step 7:** Read LinkedIn's current documentation on posting and note in `docs/claim-test.md` or the design what each user must set up.
- [ ] **Step 8:** Run `uv run ruff check . && uv run pytest`. Expected: all pass. Commit: `Choose the model from the claim test`
