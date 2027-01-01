# Social media agent

An open source web app that helps engineers and researchers write LinkedIn posts from their own work. It shows what is new in your topics, reads about the idea you pick, asks a few questions, writes a draft, checks every outside claim against its source, and publishes only what you approve. You can open every step the agent takes.

> **Status: early.** You can go from an idea to a checked post in the [web app](docs/web-app.md) or [on the command line](docs/agent.md), and copy it to LinkedIn. Each day it finds topics at the places you choose, and drafts can sound like posts you wrote before. Posting directly is not built yet. The claim check has [scores and limits](docs/claim-test.md) you should know.

![The editor: a sentence that does not match its source, and below it a new version that does](docs/screens/app-draft.png)

*A real draft by a small local model. The red sentences are why the checks exist. The card offers a new version that was checked against the source, and nothing changes until you take it.*

## Start

You need [uv](https://docs.astral.sh/uv/), [Node](https://nodejs.org) 22 or newer, [Ollama](https://ollama.com), and Docker for web search.

```bash
ollama pull ornith:9b
npm --prefix ui ci
npm --prefix ui run build
uv run social-agent app
```

## What makes it different

- **Claims are checked, not trusted.** Each outside fact is matched to a real quote, or shown as wrong, not found or impossible to check.
- **You stay the writer.** Type in the text like in any editor. The agent offers up to three versions of a sentence, each already checked, and you can go back to every older text.
- **Your words stay yours.** The agent may not invent an experience or an opinion for you, also when it starts from a headline or writes in your tone.
- **Topics from places you choose.** Papers, blogs, your own repos and notes. Each topic comes with a question only you can answer, and a warning when you wrote about it before.
- **Nothing is hidden.** You can see what went into each step, what came out, and what left your computer.
- **Free and local by default.** It runs on your own computer with a local model and no keys. Only searches, page visits and the places it reads for topics leave it.

## Read more

- [The web app](docs/web-app.md)
- [The agent on the command line](docs/agent.md)
- [Design](docs/design.md)
- [Build plan](docs/build-plan.md)
- Tests that chose the tools: [search](docs/research/search.md), [page readers](docs/research/page-readers.md), [Firecrawl](docs/research/firecrawl.md), [PDF readers](docs/research/pdf-readers.md)

## Development

```bash
uv sync
uv run pytest
npm --prefix ui test
```

MIT license.
