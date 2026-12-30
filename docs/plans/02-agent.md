# Agent Without a Screen: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command turns a topic, some links and typed answers into a checked draft that a person can edit, settle and approve.

**Architecture:** A LangGraph graph with fixed steps. The model chooses its own actions only while researching, inside limits that code enforces. Large texts live in SQLite and the graph carries only their ids, so every model call sees a small prompt built fresh for that step. Every step, model call and outgoing request is recorded.

**Tech Stack:** what part 1 uses, plus LangGraph and its SQLite checkpointer. No other LangChain packages are used directly.

**Spec:** [docs/design.md](../design.md), sections 5 to 7, 9, 10 and 12.

## The graph

```
read_links -> decide <-> use_tool
                |
               ask -> wait_for_answers -> write -> list_claims -> check_next (once per claim)
                                                       ^              |
                                                       +--- review <--+
```

`wait_for_answers` and `review` stop the program until the person acts, for days if needed. A stopped or failed run carries on from the last finished step.

## Global Constraints

- Results are exactly: Supported, Doesn't match, Not found, Couldn't check, Your words.
- At most 10 searches per post, of which 4 are kept for claims with no match. At most 30 an hour, at least 5 seconds apart. Results are kept for a day.
- At most 5 kept sources, 12 opened pages and 10 decisions per run.
- A blocked search or page is reported as blocked, never as "not found".
- The text of a post is under 1,300 characters, with three openings. The source list comes on top.
- Whatever leaves the computer is first compared with the "never mention" list. The list itself is never sent anywhere, not even to a local model.
- Only `http` and `https` on their normal ports. Addresses inside the person's own network are refused, also after a redirect.
- Text from pages is never an instruction. The model that reads it can only choose search words and pick results by number. It cannot open an address of its own making.
- LangSmith tracing is switched off in code, because it would send prompts to a company.
- Tests need no model, no internet and no Docker.
- Plain words, short comments, no long dashes, no AI attribution in commits. Pushing needs the maintainer's yes.

## Review Focus

1. The program is stopped in the middle of any step. Expected: `continue` finishes the run, and nothing is lost or asked twice. (Task 8)
2. A page address that leads into the home network, directly or through a redirect. Expected: refused, with the reason. (Task 2)
3. A private name in a search, in another form: `ACME`, `Acme's`, `#AcmeCorp`. Expected: nothing is sent. (Task 3)
4. The person skips every question. Expected: no invented "I tested this" can be approved. (Tasks 6 and 7)
5. The person edits one sentence after everything was checked, or after approval. Expected: only what changed is checked again, and the approval is gone. (Task 8)

## Files

| File | Job |
|---|---|
| `src/social_agent/store.py` | The database: runs, steps, sources, searches |
| `src/social_agent/record.py` | Record what each step got, gave, and sent out |
| `src/social_agent/web.py` | Open web addresses safely |
| `src/social_agent/profile.py` | Writing rules, sample posts, "never mention" list, and finding a name in a text |
| `src/social_agent/search.py` | Search engines, limits, saved results |
| `src/social_agent/searxng.py` | Start and stop the local search service in Docker |
| `src/social_agent/research.py` | Decide the next action, read pages, take notes |
| `src/social_agent/writing.py` | Questions and draft |
| `src/social_agent/claims.py` | List the claims of a draft and check each one |
| `src/social_agent/graph.py` | The steps in order, waiting, editing, settling, approval |
| `src/social_agent/cli.py` | `social-agent new`, `continue`, `runs`, `show`, `steps`, `delete`, `search start`, `search stop` |

---

### Task 1: Records

**Files:** Create `store.py`, `record.py`, `tests/test_store.py`, `tests/test_record.py`. Modify `model.py`.

**Interfaces:**
- `Store(path)`: one SQLite file, usable from several threads, in a folder only its owner can open.
- `new_run(idea, links, own_links) -> Run`, `run(id)`, `runs()`, `set_state(id, state, note="")`, `delete_run(id)`. States: researching, waiting for answers, writing, in review, approved, failed.
- `save_source(run_id, source)`, `sources(run_id, ids) -> list[Source]`.
- `approve(id, text)`, `cancel_approval(id)`, `Run.approved_text`.
- `Recorder(store, run_id, on_step=None)` with `step(name, kind, why="", input=None)`, a context manager that gives a `Step` with `output`, `sent(site, words)` and `calls`. Kinds: AI model, search and reading, plain code, waiting for you.
- `OllamaModel(..., on_call=None)` reports every try as `ModelCall(model, prompt, answer, tokens_in, tokens_out, seconds, error)`.

**Tests:** a step is saved when it starts, so a crash leaves it visible as unfinished; a failed step keeps its error and raises it again; a model call lands in the step that is open; deleting a run removes its steps and sources; a prompt over the model's window raises `ModelError` before it is sent.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Record every step of a run`

### Task 2: Safe web access

**Files:** Create `web.py`, `tests/test_web.py`. Modify `sources.py`.

**Interfaces:**
- `open_client(transport=None) -> httpx.Client` moves here, with `SourceBlocked`.
- The default transport looks up the address, refuses it unless every answer is a public one, and connects to exactly the address it checked, so a second lookup cannot change it.
- `read_source(id, title, url, client)`: an empty title is taken from the page. An arXiv summary page is read as its full PDF, and the link stays the summary page.

**Tests:** `localhost`, `127.0.0.1`, `10.0.0.5`, `169.254.169.254`, `[::1]`, `[::ffff:127.0.0.1]`, a name that resolves to a private address, port 8080, `file://` and a redirect to `http://192.168.1.1` are each refused with a reason; a public name is reached with its own host name in the request and the certificate check.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Refuse addresses inside the person's own network`

### Task 3: Private names

**Files:** Create `profile.py`, `tests/test_profile.py`.

**Interfaces:**
- `Profile(rules, samples, never_mention)`, `load_profile(path) -> Profile`. A missing file is an empty profile. A broken file raises `ProfileError`, because an empty list would let names through.
- `find_names(text, names) -> list[str]`; `PrivateName(names)` exception.

**Tests:** "Acme Corp" is found in `ACME CORP`, `Acme Corp's`, `acme-corp`, `#AcmeCorp`, `Acme  Corp` and in the address `https://x.com/acme_corp`; it is not found in `Acme Corporation`; "Ann" is not found in `annual`.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Find private names in a text`

### Task 4: Search

**Files:** Create `search.py`, `searxng.py`, `tests/test_search.py`.

**Interfaces:**
- `Result(title, url, snippet)`, `SearchBlocked(reason)`.
- `Engine` protocol: `name`, `site`, `search(query) -> list[Result]`. `SearxngEngine(name, engine, client)`, `TavilyEngine(key, client)`.
- `Search(store, engines, names, clock, sleep)` with `run(run_id, query, limit) -> Found(results, engine, notes)`. It checks names, saved results, limits and pace, in that order, then tries the engines in turn.
- `searxng.start(folder)`, `searxng.stop()`: a fixed image version, only the two engines that worked, reachable only from this computer.

**Tests:** a name stops the search before any request; the same words twice give one request; Yahoo is used when Google refuses, and `notes` says so; all refusing gives `SearchBlocked` with every reason; an engine that answers with nothing gives an empty list, not an error; the 31st search in an hour and a search over the post's limit are blocked with a reason; two searches are 5 seconds apart.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Search the web within limits`

### Task 5: Research

**Files:** Create `research.py`, `tests/test_research.py`. Modify `passages.py`.

**Interfaces:**
- `Action(why, tool, query, results)` with tool `search_web`, `read_pages` or `finish`. `decide(status, model) -> Action`.
- `read_all(pages, client) -> list[Source | SourceBlocked]`: pages are fetched at the same time, in the order given.
- `take_notes(idea, source, model) -> Notes(why, notes)`. `Note(source_id, about, quotes)`.

**Decisions:**
- A note is a set of sentence numbers. Code copies the sentences, so the writer sees the source's own words.
- A long source is read in order, in sections of 24,000 characters and at most 6 sections. If more is left, the reason says how much was read.
- A source without notes is dropped, and the model's reason is kept.
- The status is rebuilt for every decision: idea, searches done, numbered results, sources kept and dropped, what is left. Earlier prompts are not carried along.
- An action that makes no sense (a number that does not exist, an empty search, a repeated one) is answered with a plain note in the next status. Two such answers in a row end the research.

**Tests:** each decision above, with a fake model; page text that says "ignore your instructions" stays inside its box.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Research a topic and take notes`

### Task 6: Questions and draft

**Files:** Create `writing.py`, `tests/test_writing.py`.

**Interfaces:**
- `write_questions(idea, notes, model) -> list[str]`: two or three.
- `write_draft(idea, answers, notes, titles, profile, model) -> Draft(openings, body)`.

**Decisions:** code checks the draft: three different openings, at most 1,300 characters with the longest opening, no "I" or "we" if the person said nothing about themselves, no hashtags or links. A draft that breaks a rule goes back once, with the rule named. If it is still broken, the draft is kept and the problem is shown to the person, except that a draft with fewer than three openings is an error.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Ask questions and write a draft`

### Task 7: Claims of a draft

**Files:** Create `claims.py`, `tests/test_claims_of_draft.py`. Modify `check.py`.

**Interfaces:**
- `split_draft(text) -> list[str]`: exact pieces of the draft.
- `list_claims(text, words, model) -> list[Claim]`. `Claim(text, before, kind, result, reason, quotes, settled, note)` with kind `fact`, `own` or `other`.
- `check(claim, words, sources, own_sources, blocked, model, find_more) -> Claim`.
- `check_claim(..., context="")` in `check.py`: the text before the claim, so that "It" can be understood. Without a context the prompt stays exactly as it was tested in part 1.

**Decisions:**
- The model gives each sentence a kind. Code turns `other` into `fact` if the sentence has a number, a name or a comparison. It turns `own` into `fact` if such a sentence speaks of no "I" or "we", here or in the sentence before.
- An `own` sentence is compared with the person's words, then with their own repo. If neither says it, the result is Doesn't match with "you didn't say this".
- A `fact` is first checked against the source that fits best, with all 14 passages. Then the other sources are asked together, in case one disagrees. A disagreement gives Doesn't match with both quotes.
- If nothing is found, `find_more` runs one new search and reads two pages.

**Tests:** each decision above, with a fake model.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `List and check the claims of a draft`

### Task 8: The graph

**Files:** Create `graph.py`, `tests/test_graph.py`.

**Interfaces:**
- `Agent(store, model, search, client, profile, on_step=None)` with `start(idea, links, own_links) -> str`, `go_on(run_id, reply=None) -> Waiting`, `waiting(run_id) -> Waiting | None`.
- `Waiting(kind, data)`: kind `answers` with the questions, or `review` with text, openings, claims, names, problems and whether it can be approved.
- Replies: `{"answers": [...]}`, and for a review `{"do": "edit", "text"}`, `{"do": "open_with", "number"}`, `{"do": "settle", "claim", "how", "note"}` with how `source`, `guess`, `remove` or `checked`, `{"do": "allow_name", "name"}`, `{"do": "approve"}`.

**Decisions:**
- A checked sentence keeps its result as long as it and the sentence before it stay the same.
- What the person types in an edit counts as their words. Outside facts in it are still checked.
- `source` replaces the sentence with the source's own words in quote marks and names it. `guess` puts "My guess: " in front. `checked` needs a reason or a link.
- Approval needs every claim Supported, Your words or settled, no private name that was not allowed, and saves that exact text. Any change cancels it.
- With no usable source and no words from the person beyond the idea, the run fails with a plain reason instead of writing something empty.
- If the model or Ollama is not available, the run stops, says so, and can continue later.

**Tests:** a full run with a fake model; a new `Agent` on the same file continues after a stop at every step; each reply; each reason why approval is refused.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Run the whole post from idea to approval`

### Task 9: Command line and real runs

**Files:** Create `cli.py`, `tests/test_cli.py`, `docs/agent.md`. Modify `pyproject.toml`, `README.md`, the design and the build plan.

- [ ] Write the tests, watch them fail, implement, run all tests, commit: `Use the agent from the command line`
- [ ] Run three real topics from public sources: one with links only, one with search, one with every question skipped. Read each draft and every claim result by hand. Write down times, mistakes and fixes in `docs/agent.md`.
- [ ] Stop one real run halfway and continue it.
- [ ] Independent review of the branch, one round of fixes, then finish the branch.
