# Social media agent

[![checks](https://github.com/sahin1994/social-media-agent/actions/workflows/checks.yml/badge.svg)](https://github.com/sahin1994/social-media-agent/actions/workflows/checks.yml)

**Write LinkedIn posts from your own work, and see which sentences are true.**

An AI agent that finds topics, reads the sources, asks what you think, and writes a draft. Then it checks every claim against a real quote. Nothing counts as your experience unless you said it, and nothing is finished until you approve it.

It runs on your own computer with a small open model. No account, no keys, no cost.

![A sentence says 9% where the study says 19%. The app marks it, writes a version that matches the source, and the sentence turns green](docs/images/demo.gif)

*The app at work, without the waiting. The study is real, the personal answers are made up, and I put in the wrong number on purpose.*

**On this page:** [why](#why-i-built-it) | [how it works](#how-it-works) | [results](#results) | [try it](#try-it) | [what is inside](#what-is-inside) | [limits](#limits)

## Why I built it

A language model can write a post in seconds. Two things go wrong, and both are embarrassing in public: it gets a fact slightly wrong, and it invents an experience for you.

While I built this, a draft about a new paper said "That habit led me to build ZizkaDB". That is somebody else's product. The check marked the sentence before it could go anywhere.

So the model never gets the last word:

| The problem | What this app does |
|---|---|
| A number or a meaning is slightly wrong | Each claim is compared with the sentence in the source. You see the quote |
| The quote itself is invented | The model only points to a sentence by its number. Code copies it from the page |
| "I tried this last month", and you never did | A sentence about you counts only if you said it |
| A page is blocked, and the tool says "no evidence" | Blocked is shown as blocked, never as "Not found" |
| A confidential name slips out | Every search and every post is compared with your private list first |

## How it works

![From an idea to an approved post: read, decide, ask, write, check, you decide](docs/images/how.svg)

The order of the steps is fixed, and the model chooses freely at only one of them. That makes the agent easy to limit, to test and to watch. Every step is saved, so a post can wait for your answer for days or carry on after a crash.

**Each sentence has the color of its result.** Click one to see the quote, or ask for a new version. Each version is checked before you see it, and nothing changes until you take it.

![A draft with supported, doubtful and own sentences, and the quote beside it](docs/images/draft.png)

**Topics come from places you choose:** papers, blogs, your own repos and notes. Each comes with a question only you can answer.

![Today: topics from papers and an own repo](docs/images/app-today.png)

**You can open every step.** What went in, what came out, how long it took, and what left your computer.

![Agent activity: a list of steps, with one opened](docs/images/app-activity.png)

More in [how it works](docs/how-it-works.md).

## Results

50 claims about 15 public sources, 30 of them wrong on purpose:

| Checker | Wrong claims shown as supported | True claims shown as supported |
|---|---|---|
| Compare the numbers only | 17 of 30 | 19 of 20 |
| **This app, with a 9B model on a laptop** | **0 of 30** | **17 of 20** |

This is a small test, and I improved the checker with it, so expect a lower score on new claims. A second test with 100 new claims is still to come. [All results](docs/results.md), also the bad ones.

## Try it

You need [uv](https://docs.astral.sh/uv/), [Node](https://nodejs.org) 22 or newer, and [Ollama](https://ollama.com). Docker is only needed for web search.

```bash
git clone https://github.com/sahin1994/social-media-agent
cd social-media-agent
ollama pull ornith:9b
npm --prefix ui ci
npm --prefix ui run build
uv run social-agent app
```

The browser opens at `http://127.0.0.1:8060`. Start with an idea and a link, for example a paper you read. A post takes the agent one to five minutes. It was built and tried on a Mac with 48 GB of memory, and the model itself uses about 5 GB. [The guide](docs/guide.md) explains each screen and the command line.

## What is inside

- **Agent:** Python, LangGraph, Pydantic, Ollama
- **Reading:** Trafilatura for pages, pypdfium2 for PDFs, SearXNG for search
- **App:** FastAPI, React, TypeScript, Tiptap, SQLite
- **Tests:** 880 in Python and 103 for the screens. They need no model, internet or Docker
- **Evaluation:** claims, own words, disagreeing sources and voice, each [repeatable with one command](docs/results.md#repeat-the-tests)

Each tool was chosen after a test on the same pages and searches. Sometimes the simpler one won: a plain page reader was as good as one with a full browser, in less than half the time. [Decisions and numbers](docs/decisions.md).

## Limits

- It marks some true sentences as wrong. You can settle those with one click and a reason.
- Drafts often stay too close to the words of a source. The app lists those sentences.
- It works in English, and for LinkedIn only. You copy the text and post it yourself.
- So far only the builder has used it.

Next: the test with 100 new claims, a demo that runs without a model, and trials with other people.

## License

[MIT](LICENSE)
