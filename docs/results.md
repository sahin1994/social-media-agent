# Results

Everything here was measured with `ornith:9b`, a small open model, on a Mac with an M5 Pro. The good and the bad numbers are both here.

## Can a small model check a claim?

50 claims about 15 public sources: 20 true, 10 with a wrong number, 10 with a wrong meaning, and 10 about something the source does not say. The mistake that matters most is a wrong claim shown as supported.

| Checker | Wrong claims shown as supported | True claims shown as supported | Middle time |
|---|---|---|---|
| Compare the numbers only, no model | 17 of 30 | 19 of 20 | |
| `qwen3.5:latest` | 1 of 30 | 18 of 20 | 5.6 s |
| **`ornith:9b`**, the default | **0 of 30** | **17 of 20** | 5.2 s |

These are the scores of the second round. In the first, both showed 0 of 30 wrong claims as supported, but fewer true ones: 15 with `ornith:9b` and 12 with `qwen3.5`.

**Read them with care:**

- An AI assistant wrote the claims and their labels. A person checked 5 of the 50 and disagreed with one.
- The checker was improved with these same claims, so new ones will probably score lower. A second test with 100 new claims, marked by a person, is still to come.

## Does it notice words you never said?

Sentences the model wrote as if the person had said them:

| Group | Invented ones let through | True ones accepted |
|---|---|---|
| Used while building | 0 of 13 | 9 of 11 |
| New | 1 of 8 | 6 of 6 |

One rule was added after the new group was seen. In 20 drafts for a person who skipped every question, none invented an experience. Three said "we" or "us" for people in general, and the app points that out.

## Does it see when two sources disagree?

It found 6 of 6 real disagreements with 2 false alarms in 8 in the group used while building, and 5 of 5 with no false alarm in 5 in a new group.

## Topics and repeats

- Seven places with 320 new items were read in about 4 seconds. 21 fit the topics, and the model chose five of them in about half a minute.
- The warning "you wrote about this before" found 16 of 18 repeated ideas and was wrong for 1 of 16 others. It was tuned on these posts, so expect less on yours.

## Time for one post

One to three minutes with given links, and three to four and a half with web searches, without the time you take to answer.

## What goes wrong

- **True sentences are sometimes marked as wrong.** Expect to click "It is true" now and then.
- **Drafts stay close to their sources.** A draft with ten or more words in a row from a source is written a second time. What is still copied is listed beside the draft.
- **A new version can sound more certain than its source** and still be marked as fitting. Read it before you take it.
- **"A study by arXiv"** still happens, although arXiv only hosts the paper.
- **Web search without a key is fragile.** In the full runs Google refused every search, and Yahoo answered all of them. An engine that refuses is left alone for an hour, and the app says so.
- **Nobody except the builder has used it for long.**

Small known problems: after a pause, the places of a topic search are counted twice. "Not for me" on an earlier topic cannot be taken back. A topic without a normal word, such as "C++", never matches. The address of a feed that a page names is not compared with your private names. After a crash in the middle of a decision, the next click repeats the old one.

## Repeat the tests

With Ollama running:

```bash
uv run python -m evals.run_claims first --model ornith:9b --round 3
uv run python -m evals.own_words
uv run python -m evals.conflicts
uv run python -m evals.voice silent
```

The claims, labels and earlier results are in [`evals/`](../evals).
