# The agent on the command line

This is part 2 of the [build plan](build-plan.md): the whole way from an idea to an approved post. The [web app](web-app.md) uses the same agent and the same posts.

## Start

You need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with the model `ornith:9b`.

```bash
uv sync
uv run social-agent new "Agents repeat the same fix" --link https://example.com/a-study
```

The agent reads the pages, asks you two or three questions, writes a draft and checks every claim. Then you decide.

| Command | What it does |
|---|---|
| `new "IDEA"` | Starts a post. `--link` gives a page to read, `--mine` gives your own page or repo. With a link, the idea can be left out |
| `today` | Finds topics at your places, once a day. `--again` looks once more |
| `new --topic N` | Starts a post from a topic |
| `app` | Opens the [web app](web-app.md) |
| `continue [ID]` | Carries on, also after a crash or Ctrl+C |
| `runs`, `show ID` | Lists posts, shows one |
| `steps ID [NUMBER]` | Shows what the agent did, what it sent and where, or one step in full |
| `delete ID` | Deletes a post with its sources, steps and searches |
| `search start`, `search stop` | The search service. It runs in Docker on your computer |
| `profile` | Shows the file with your topics, rules, old posts, places and private names |

Without the search service the agent uses only your links and your words. Everything is kept in `~/.social-media-agent`.

## The steps

```mermaid
flowchart LR
    P[Open pages] --> N[Take notes] --> D{Decide}
    D -->|search| S[Search the web] --> D
    D -->|read| P
    D -->|enough| Q[Write questions] --> A[/Your answers/] --> W[Write the draft]
    W --> L[List the claims] --> C[Check each claim] --> R[/Your decision/]
    R -->|edit or settle| L
    R -->|ask for versions| V[Write and check versions] --> R
    R -->|approve| E[Approved text]
```

The model chooses what to do only at "Decide". There it can make at most 10 decisions, 6 searches and 12 page visits, and keep 5 sources. A claim that no source speaks about gets one search of its own, with at most 2 pages. All searches together are at most 10 for a post. Every step is saved, so a stopped run loses at most the step it was in.

## What a claim can be

| Result | Meaning |
|---|---|
| Supported | A source says the same, and the quote is shown |
| Your words | You said or typed it, or you took it as your view. Correcting the spelling of a sentence the model wrote does not make it yours |
| Doesn't match | A source says something else, or you never said it |
| Not found | Every page that was tried could be read, and the parts that fit best do not say it |
| Couldn't check | A page, a search or the model did not work, or the claim is of a kind the check cannot judge. `c` tries again |

A post can only be approved when every open claim is settled: take a version that fits, remove it, or say why you know it is true. Any change of the text cancels the approval, and only changed sentences are checked again.

## Changing the text

| You type | What happens |
|---|---|
| `source 3` | Claim 3 is written again so that it says what its source says |
| `said 3` | Claim 3 is written again from what you said |
| `view 3 because small models are cheaper` | Claim 3 becomes your view, with your reason in it |
| `shorter 3`, `plainer 3`, `change 3 less dramatic` | The same claim in other words. Without a number, the whole post |
| `u`, `r` | Undo, redo |
| `versions`, `restore 2` | Lists the versions, goes back to one |

You see up to three versions with their results. A number takes one, Enter keeps your text. The model never changes the post by itself.

## What leaves your computer

- The words of a search. For a claim that no source speaks about, this is the whole sentence from your draft.
- The addresses of the places you chose for topics. They are asked only for what is new. A folder is read on your computer.
- The addresses of pages. Each one is listed in the step that opened it, but not the further addresses a site leads to.
- Names on your "never mention" list are never searched, and they stop the approval until you allow them. Other spellings such as `#AcmeCorp` or `Acme's` are found too. A name inside one small word, such as `acmecorp` for "Acme", is not, so add that spelling to the list.
- The model runs on your computer. LangGraph's tracing service is switched off in the code.

## What the trials showed

Runs with given links took about one to three minutes with `ornith:9b` on a Mac with an M5 Pro. Two runs with real web searches took three to four and a half minutes, because they read more pages.

- It wrote "I still feel faster" and "it ran the tests, saw them pass" for a person who never said so. Both were caught.
- It described one study as two, because the study and the page about it were both given. Sources with the same title are now one.
- A true sentence was marked "Doesn't match", because the model misread one of two sources. The person can settle it by hand.
- It copied whole sentences from a source. Now a draft with ten or more words in a row from a source is written a second time, and what is still copied is shown to you.
- It called a news site the author of a study. It is now told the difference, and the clearest cases are written again. In the last run it still wrote "a study by arXiv", so check who did a study.
- With several sources, a page about something else was often taken for a disagreement. A second question now sorts these out. In the last run two of six sourced claims still got such a false alarm.
- Google refused every search from this computer. Yahoo answered all of them. An engine that refuses is left alone for an hour.

On sentences written for the test, the check for the person's own words let through 0 of 13 invented ones in the group it was improved on, and 1 of 8 in a new group. It accepted 9 of 11 and 6 of 6 true ones. One rule was added after the new group was seen. These groups are small and were written by the builder.

The question about disagreements found 6 of 6 real ones with 2 false alarms in 8 in the group it was improved on, and 5 of 5 with no false alarm in 5 in a new group. You can repeat this with `uv run python -m evals.conflicts`.
