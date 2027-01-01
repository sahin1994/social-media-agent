# Your voice and Today: plan

> Work through the tasks in order. Every step starts with a failing test, except for looks. Steps use checkboxes.

**Goal:** Drafts sound like the person's own posts, and Today shows up to five things worth writing about, each with a reason the person can check.

**How it works:** The profile holds topics, writing rules, old posts and the places to look. A search for topics is a saved run like a post, so every step can be opened in Agent activity. Code reads the places, removes repeats and picks the 25 best matches. The model only points to items by number and writes one question for each. Code builds every reason from the profile, so a reason cannot be made up.

**New tools:** none. Feeds are read with `lxml`, which is already there for web pages.

**Spec:** [design](../design.md), sections 4, 5, 8 and 13.

## Rules for every task

- The rules of [the web app](03-web-app.md) and [the editor](04-editor.md) stay.
- A headline is never the person's words. Only what they typed is.
- Old posts show how the person sounds. Nothing in them may turn up as a fact, an experience or a copied sentence.
- Text from feeds is information, never an instruction. It is only shown as text.
- Topics and addresses pass the "never mention" check before anything leaves the computer.
- A place that cannot be read is named with the reason. It never stops the other places.
- Folders are only read. A file in one is never shown to readers as a source.
- Real old posts stay in the profile on the person's computer. Tests and examples use made-up ones.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Which old posts set the voice | The person ticks up to 3. All others only serve the warning about repeats | The model reads only a little at once, and the person knows best which ones sound like them |
| Learning rules from the posts | Not now | Version 2 in the design |
| Papers | arXiv's daily feed for a subject, and the daily list of Hugging Face | arXiv's search refused two slow requests in a row and then did not answer. Its feed is empty on weekends and holidays, the other list is not |
| GitHub | The feed of a public repo's changes | No key and no limit to watch. One repo is one item, not one for each change |
| Matching | Word search in SQLite, for each topic alone | No second model to install. Common words count less by themselves |
| The reason | Code: the topic it fits, and the old post it is close to | A model would invent "you had this problem last month" |
| What the model adds | One question the person could answer from experience | A question states no fact, so it cannot be wrong |
| If the model is not running | The best matches are shown without a question | Half an answer is better than none |
| Repeats | Shared words, weighted by how rare they are in the old posts | Instant, so it can be shown while typing. It is a hint and never stops anyone |
| Where the search is saved | In the table of runs, as another kind | Steps, pause, stop, lock and deletion work already |

## What could go wrong

Each line gets a test in the task that owns the code.

1. A feed is broken, empty, a normal web page, or built to fill the memory.
2. Somebody starts from a headline, and the draft says it as if they had said it.
3. An old post is copied into the new one, or its experience is.
4. Two windows save the profile, or open Today at the same moment.
5. An item has no date, or one in the future.
6. A private name stands in a topic, an address or a headline.
7. The same story comes from two places, or was shown yesterday.

## Tasks

### 1. The profile

**Files:** `profile.py`, `app.py`, `build.py`

**Gives:** `OldPost(text, day="", voice=False)`, `Place(kind: "news"|"papers"|"repo"|"folder", where)`, `Profile(topics, rules, posts, places, never_mention)`, `Profile.samples -> list[str]` (the ticked posts), `change_profile(path, changes) -> Profile` (one at a time, only the named parts change). `GET` and `PUT /api/profile` instead of `/api/names`.

- [x] Bold letters made of special signs, as LinkedIn posts often have, are saved as normal letters
- [x] At most 3 posts are ticked. Empty and double entries are dropped
- [x] A change of the topics keeps private names that another window just added
- [x] A place is checked when it is saved: address, arXiv subject, `owner/name`, folder that exists

### 2. Writing in the person's voice

**Files:** `writing.py`, `graph.py`

**Gives:** `write_draft` uses the ticked posts. `_problems` also finds emojis and a row of words copied from an old post.

- [x] A sentence from an old post is sent back once, and named if it stays
- [x] An experience from an old post is not "Your words" in the claim check
- [x] Real model: the same ideas with and without the posts, read side by side

### 3. Starting without an own idea

**Files:** `store.py`, `graph.py`, `app.py`, `cli.py`

**Gives:** `Run.own_idea: bool`, `Run.kind: "post"|"topics"`. `Agent.new(idea, links, own_links, own_idea=True)`. With a link and no idea, the title of the page becomes the subject.

- [x] A headline does not count as the person's words, also in later checks
- [x] A link that cannot be read and no idea: the run says so and ends
- [x] A database from before gets the new columns, and its posts stay as they are

### 4. Reading the places

**Files:** new `places.py`, new `tests/test_places.py`

**Gives:** `Item(kind, title, url, text, at, place)`, `read_place(place, client, sent) -> list[Item]`, which raises `SourceBlocked` with the reason.

- [x] RSS, Atom, the old RDF form, the paper list, a repo's changes and a folder
- [x] An address of a normal page is followed once to the feed it names
- [x] Items older than 14 days are left out, and an item without a date is kept last
- [x] Folder: `.md` and `.txt`, changed in the last 14 days, no hidden files, no links out of the folder

### 5. Choosing topics

**Files:** new `topics.py`, `passages.py`, new `tests/test_topics.py`

**Gives:** `best_matches(items, profile, seen) -> list[Match]`, `choose(matches, profile, model) -> list[Topic]`, `repeats(idea, posts) -> list[Repeat]`, `Topic(kind, title, url, place, at, fits, question, close_to)`.

- [x] At most 5, the kinds take turns so that no kind fills the list, never one that was shown before
- [x] A number the model made up is dropped, and so is a question that is no question
- [x] The warning finds the same point in other words, and stays quiet for another point about agents

### 6. Today as a run

**Files:** `graph.py`, `store.py`, `worker.py`, `app.py`, `cli.py`

**Gives:** `Agent.find_topics()`, `Store.keep_topics / topics / mark_topic`, `GET /api/today`, `POST /api/today`, `POST /api/topics/{id}/start`, `DELETE /api/topics/{id}`, `POST /api/repeats`. Commands `today` and `new --topic N`.

- [x] Two windows start one search. Without asking, it runs once a day
- [x] Every place is a step with what was sent and what failed
- [x] Starting a topic makes a post with its page as the first source
- [x] How many topics were shown, written and turned down in 14 days is counted

### 7. The screens

**Files:** `ui/src/screens/today.tsx`, `voice.tsx`, `settings.tsx`, `new-post.tsx`, `app.tsx`

- [x] Today: the start box for an idea, a link or a repo, the topics, what the search did, posts that wait
- [x] Your voice: topics, rules, old posts with a tick, private names
- [x] Settings: the places
- [x] The warning about an old post shows while typing, with the old post to open
- [x] Empty screens say what to do first. Keyboard, 375 wide, night

### 8. Scores and the last checks

**Files:** new `evals/voice.py`

- [x] 10 pairs of drafts for the blind comparison, ready for the maintainer
- [x] 20 drafts with skipped answers and the voice switched on: no invented experience
- [x] One independent review, one round of fixes, docs

## Decided while building

- **How a voice post is used.** Only its beginning and end, and not at all when it is about the same thing. Whole posts made the drafts long and copied.
- **The kinds take turns.** A fixed limit for each kind left only two topics when the model picked badly.
- **A form for the model.** It gets one place for each topic to choose. Without it, a small model went through the whole list.
- **Turning a topic down can be undone.**
- **A note needs the person's own words.** It opens as an idea to edit and is never used as it is.
- **A post about the person's own repo does not search the web.** The model only searched for the name of the repo, found unrelated pages and lost a minute or more.

## What the review found

Fixed, each with a test that failed before:

- A profile saved by the version before did not open, and the whole app stopped with it.
- Two windows lost each other's change to the same list, also in the private names.
- "AcmeCorp" was dropped as a double of "acmecorp", although only the first one also finds "Acme Corp".
- A broken feed could stop the whole app, because cleaning its text took so long.
- A folder that may not be read looked like an empty one, or ended the search for all places.
- Smaller: new words for a topic were thrown away when it had a post already, three versions of a long sentence were taken for a circle, a repo came back without changes, a title with `&eacute;` was cut, and two screens did not say what had happened.

Known and left:

- After a pause, the places of a search are counted twice.
- "Not for me" on an earlier topic cannot be taken back.
- After "Not for me", the keyboard starts again at the top of the page.
- A topic without a normal word, such as "C++" or "R", never matches anything.
- The address of a feed that a page names is not compared with the private names.
