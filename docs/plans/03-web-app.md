# Web app: plan

> Work through the tasks in order. Every step starts with a failing test, except for looks. Steps use checkboxes.

**Goal:** A person who has not seen the code goes from an idea to a copied LinkedIn post in the browser, and can open every step the agent took.

**How it works:** One Python process serves a small JSON API and the built React app on 127.0.0.1. Each run works in its own thread with its own `Agent`, and all of them share one store and one search. The database stays the only truth: the screens read it, so a run started on the command line shows up too, and a restart loses nothing.

**New tools:** FastAPI, uvicorn. In the browser: React, TypeScript, Vite, TanStack Query, React Router, and two self-hosted typefaces. Vitest for tests.

**Spec:** [design](../design.md), sections 5 to 7 and 10 to 13. Pictures are in [screens](../screens/).

## Rules for every task

- Only 127.0.0.1 and localhost are served. A request with another Host, or a change that comes from another website, is refused.
- The page loads nothing from the internet: no typefaces, scripts or pictures from other sites.
- The results are exactly: Supported, Doesn't match, Not found, Couldn't check, Your words. Color never carries meaning alone.
- Only text the person approved can be marked as published. Any change of the text or its sources cancels the approval.
- Text that the model wrote never becomes "the person's words", also not through undo.
- Source text is shown as text, never as HTML. Links open only http and https addresses.
- Tests need no model, internet or Docker.
- Everything works by keyboard and in a window 375 wide. Buttons are at least 44 high.
- Plain words, short comments, no long dashes.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Editor | A plain text field in the same type, not Tiptap. Replaced by [the new editor](04-editor.md) | The text has no formatting. The highlighted view and the field swap places |
| Live steps | Server-sent events that only say "something changed" and carry the text being written | The page then reads the normal API, so there is one source of truth and nothing to replay after a lost connection |
| Two runs at once | Allowed. Ollama makes them wait in turn | No queue of our own |
| Same run in two windows | A file lock for each run. The second one is told that the run is busy | Also protects against the command line running at the same time |
| Sources in the post | At the end by default. Or in the first comment, or left out | Agreed on 2026-12-30 |
| Approve and copy | Two buttons | Approving saves the exact text. Copying needs its own click in some browsers |

**Left for later:** "Run again from a step", Today and Your voice (part 4), posting directly (part 5), demo mode (part 6).

## What could go wrong

Each line gets a test in the task that owns the code.

1. The program is closed in the middle of a step. After a restart the post says that it stopped, and "Carry on" works.
2. The same button is clicked twice, or in two windows. The change happens once.
3. A private name stands only in the title or address of a source, not in the text. Approval is still blocked.
4. The person's typed answers are not lost by a reload or by adding a source.
5. The same sentence stands in the text twice. The highlight and the buttons act on the right one.

## Tasks

### 1. Watch the text and stop a run

**Files:** `model.py`, `graph.py`, `store.py`, new `tests/test_stopping.py`

**Gives:** `OllamaModel.on_text(text_so_far)`. `Agent.live: str`, `Agent.pause()`, `Agent.stop()`, `Agent.close()`. `Store.hold(run_id)` (raises `Busy`), `Store.is_held(run_id)`. `Agent.new(idea, links, own_links) -> run_id`; `start` is `new` and then `go_on`.

- [ ] The model answers in pieces, and `on_text` hears the text so far. An answer that is cut off is an error, not a short answer
- [ ] `pause()` ends the run after the current step, `stop()` in the middle of an answer. Both raise `Stopped`, keep finished steps, and `go_on` continues
- [ ] After `stop()` nothing more is sent out of the computer
- [ ] A held run cannot be continued or deleted. A lock of a program that ended is free

### 2. The text that goes out

**Files:** `review.py`, `graph.py`, `store.py`, `cli.py`, `tests/test_review.py`, `tests/test_graph.py`

**Gives:** `Post.cite: "end" | "comment" | "none"`, `Post.before` for one undo. `final_text(post, sources)`, `sources_text(sources)`. Replies `{"do": "cite", "where"}`, `{"do": "undo"}`. `Agent.look(run_id) -> dict` for the screens, also while claims are checked. `Agent.published(run_id)`, state `published`.

- [ ] The approved text holds the sources when they stand at the end
- [ ] Private names are also looked for in the sources that will be shown
- [ ] Undo brings back text, claims and results, and adds nothing to the person's words
- [ ] Only an approved post can be marked as published
- [ ] `look` says `running`, `waiting`, `stopped` or `done`

### 3. Add a source, ask for a change

**Files:** `graph.py`, `writing.py`, `store.py`, `tests/test_graph.py`, `tests/test_writing.py`

**Gives:** reply `{"links": [...]}` while questions wait. Reply `{"do": "change", "ask", "claim"}` in review. `change_text(...) -> tuple[str, list[str]]`.

- [ ] An added link is read, and the same questions wait again
- [ ] A change rewrites the text, the new sentences are checked, and undo works
- [ ] If the model fails, the text stays as it was and the person is told

### 4. The server

**Files:** new `build.py` (from `cli.py`), `worker.py`, `app.py`, `tests/test_worker.py`, `tests/test_app.py`; `cli.py` gets `social-agent app`

**Gives:**

| Request | Does |
|---|---|
| `GET /api/status` | Model, search, memory, limits |
| `POST /api/search` `{"on"}` | Starts or stops the search service |
| `GET, PUT /api/names` | The private names |
| `GET, POST /api/posts` | List, start |
| `GET, DELETE /api/posts/{id}` | Everything for the screens, delete |
| `PUT /api/posts/{id}/answers` | Keeps typed answers |
| `POST /api/posts/{id}/reply` | Any reply the agent knows |
| `POST /api/posts/{id}/continue`, `/pause`, `/stop`, `/published` | |
| `GET /api/posts/{id}/steps`, `/steps/{n}` | Short list, one step in full |
| `GET /api/posts/{id}/live` | Events while it runs |

- [ ] A reply that cannot be used is answered at once with the reason, and nothing runs
- [ ] Wrong Host, other websites and other content types are refused
- [ ] Unknown posts give 404, busy ones 409, each with a sentence a person understands

### 5. The screens

**Files:** new folder `ui/`, built into `src/social_agent/ui_dist` (not in git, but in the package)

- [ ] Base: colors of both themes, side menu, routes, new post, list of posts
- [ ] Research, Questions
- [ ] Draft and check: highlights, notes beside the text, settle, edit, undo, openings, ask for a change
- [ ] Publish: exact preview, checks, sources, approve, copy, "I posted it"
- [ ] Agent activity: steps with bars, one step in full, what left this computer, pause, stop, carry on
- [ ] Settings: model, search, private names, theme

### 6. Try it, review it, write it down

- [ ] One full post with the real model and real searches, in the browser, wide and narrow, in both themes
- [ ] Independent review, then one round of fixes, each with a failing test first
- [ ] `README.md`, `docs/web-app.md`, build plan, checks on GitHub for the screens
