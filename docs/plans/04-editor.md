# The editor: plan

> Work through the tasks in order. Every step starts with a failing test, except for looks. Steps use checkboxes.

**Goal:** A person types directly in the colored draft and gets rewrites that blend in, are checked before they are used, and never touch the post until the person takes one.

**How it works:** A suggestion is a record of its own, next to the post. The model writes only the new sentences, code finds their place by the exact old sentence, and taking one is a single change of the post that is saved as a new version. In the browser a Tiptap editor holds plain text. After every keystroke the sentences are matched again with the checked ones, so a color can only stand on the exact words that were checked.

**New tools:** Tiptap core and its small text packages (MIT). Its paid AI tools are not used.

**Spec:** [design](../design.md) and what came out of the first real use on 2026-12-31: "Say it's my guess" only put a label in front, "Use the source's words" pasted a title and a quote, and editing needed a separate box without colors.

## Rules for every task

- The rules of [the web app plan](03-web-app.md) stay: results in the same words, model text never becomes the person's words by being typed again, only approved text can be published, nothing is loaded from the internet, everything works by keyboard and in a window 375 wide.
- A suggestion is never part of the post, so it cannot be copied, approved or published.
- A suggestion for a sentence that was changed meanwhile is refused. It is never put in a similar place.
- A suggestion starts no web search. A sentence without a clear result is checked in full after it was taken.
- The person is never locked out: typing works while the agent writes or checks. Any decision of the person ends a suggestion that is still being checked.
- What the person typed is kept until it is saved or thrown away on purpose, also when the window is closed.
- If something fails, the post is as it was before, and the reason is shown.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Editor | Tiptap with paragraphs, line breaks and text only | Colors while typing, and blog articles with formatting are planned for later. CodeMirror fits plain text better but not those |
| Colors while typing | Match all sentences again after each change (tried: 2,400 random changes, no wrong color) | Nothing has to be moved along, so nothing can drift |
| Where suggestions live | Their own table, outside the saved steps of the graph | The post cannot be harmed by a suggestion that was cut off |
| Suggestions inside the text | No. The old sentence is crossed out, the new one stands on a card below it | BlockNote puts both into the text and has to clean up when one is accepted |
| Finding the place | Exact old sentence, and its number only if it stands there twice | Aider refuses too when it cannot find the old text |
| When typed text is checked | When the person asks for it, with a button or Cmd+Enter | A check can use up web searches, and there are only ten for each post |
| Changes of the whole post | A list of changed sentences, each taken or left | A small model asked for the whole post also changes what nobody asked about |
| Undo | Every change is a version with a parent. Undo goes to the parent, redo to the newest child, and any version can be opened | Nothing is ever lost, also not after an undo and a new change |

## What could go wrong

Each line gets a test in the task that owns the code.

1. The same sentence stands in the text twice, and the suggestion was for the second one.
2. The person types above a sentence while its rewrite is written, so its number changes.
3. The app is closed, or Ollama stops, while versions are written or checked.
4. A rewrite says "can" where the source says "could", or brings a number the source does not have.
5. A post from before this change is opened, with its old kind of undo and "Marked as your guess".
6. The person has unsaved changes and approves the old text on the Publish screen.

## Tasks

### 1. Sentences are cut the same way everywhere

**Files:** `passages.py`, `claims.py`, `tests/shared/sentences.json`, `ui/src/editor/sentences.ts`

**Gives:** Python `cut_sentences(line) -> list[str]`, used for drafts and for sources. In a source only dates are kept together, because cutting it like a draft made three claims of the claim test worse. TypeScript `split`, `align`, `mark(text, claims) -> Marked[]` with `claim = -1` for a changed sentence.

- [x] "Dec. 10, 2025" stays together, "It ended in Dec. We went home." does not. The same list of cases runs in Python and in TypeScript
- [x] A sentence that leans on a changed one loses its result too

### 2. Versions

**Files:** `store.py`, `review.py`, `graph.py`, `app.py`

**Gives:** `Store.keep_version(run_id, number, parent, what, post)` (writing the same number again updates its post), `Store.versions(run_id)`, `Store.version(run_id, number)`. `Post.version: int`. Replies `undo`, `redo`, `{"do": "restore", "version": n}`. `look()["post"]["versions"]`, `can_undo`, `can_redo`. `GET /api/posts/{id}/versions/{n}`.

- [x] Undo twice, change something, and the undone versions can still be opened
- [x] A restored version keeps its results, so nothing is checked again. Approval is always cancelled
- [x] Going back never turns the model's sentences into the person's words
- [x] Deleting a post deletes its versions and suggestions. A post from before gets version 1 when it is opened

### 3. Write and check suggestions

**Files:** new `suggest.py`, new `tests/test_suggest.py`

**Gives:**
- `How = "source" | "said" | "view" | "shorter" | "plainer" | "ask"`
- `Version(text, state: "checking" | "fits" | "look" | "unsure", reason, added, quotes, result)`
- `Change(number, old, before, versions, used)` and `Suggestion(how, ask, words, state: "writing" | "checking" | "ready" | "failed", problem, changes)`
- `write(request, ...) -> list[Change]` and `check_version(change, version, ...) -> Version`

- [x] Each `how` has its own short question to the model, with the sentences around, and three differently built versions for one sentence
- [x] For more sentences or the whole post the model names the numbers it changes. A number that does not exist, or was not asked for, is dropped. Unchanged ones are dropped too
- [x] Code checks first: a new number, "could" that became "can", a row of words copied from the source, a full title, a link, a hashtag, a label with a colon, a view that reads like a fact
- [x] Then the model: against the sources the sentence came from, or against the person's words. For a view these are the old sentence and the reason the person gave. What was added is named

### 4. Suggestions next to a run

**Files:** `graph.py`, `store.py`, `worker.py`, `app.py`, `review.py`

**Gives:** `Agent.suggest(run_id, request)`, which saves after every version. `Worker.suggest(run_id, request)`, `Worker.drop(run_id)`. `POST /api/posts/{id}/suggest`, `DELETE /api/posts/{id}/suggest`. Reply `{"do": "accept", "picks": [[change, version], ...], "text": <the text in the editor>}`. The steps "change_draft" and the settling with "guess" and "source" go away.

- [x] Asking for a suggestion changes no byte of the post, also when it fails or is stopped
- [x] Taking a version that fits needs no new check. One that does not fit stays open. One that was not checked yet is checked in full
- [x] The reason somebody gave for a view counts as their words after they took it
- [x] Unsaved typing is sent along, and both land in one version
- [x] Any reply while versions are still checked stops the checking first

### 5. The command line

**Files:** `cli.py`

**Gives:** `source 3`, `said 3`, `view 3 because ...`, `change 3 ...`, `change ...`, `redo`, `versions`, `restore 2`. After a suggestion: a number takes it, Enter keeps yours.

### 6. The editor

**Files:** `ui/src/editor/document.ts` (text in and out), `paint.ts` (colors), `editor.tsx`, `words.ts` (which words changed), `screens/draft.tsx`, `styles.css`

- [x] Type in the colored text. A changed sentence is grey, all others keep their color
- [x] What was typed is kept over a reload and a closed window, and nothing can be approved until it is checked or thrown away
- [x] Undo and redo work for typing first, then for versions. Cmd+Z, Shift+Cmd+Z, Cmd+Enter
- [x] The sentence with the cursor shows its result and quote on the side
- [x] Pasting and copying keep paragraphs and leave formatting out

### 7. The menu and the cards

**Files:** `ui/src/editor/menu.tsx`, `card.tsx`, `screens/draft.tsx`

- [x] A small menu opens at the clicked sentence or the selected words, with what fits first. Match the source comes before Make it my view
- [x] The card stands below the sentence with "1 of 3", the changed words marked, the result, Use this, Keep mine, Try again. No field to edit it first: after taking it, the text itself can be typed in
- [x] For the whole post there is a card for each changed sentence, and "Use all that fit"
- [x] The focus goes to the card and comes back to the text. Everything has a name for screen readers

### 8. Versions on the screen, and the last checks

- [x] A list of versions with what was done, a look at each one, and "Go back to this one"
- [x] Real model: rewrites for real sentences of two posts, judged by reading them. The claim test is run again because of the new cutting
- [x] Real browser: Chrome with typing, pasting, selecting, both windows sizes, light and night
- [x] One independent review, one round of fixes, docs
