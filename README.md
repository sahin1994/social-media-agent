# Social media agent

An open source web app that helps engineers and researchers write LinkedIn posts from their own work. It reads about your idea, asks a few questions, writes a draft, checks every outside claim against its source, and publishes only what you approve. You can open every step the agent takes.

> **Status: early.** You can go from an idea to a checked post in the [web app](docs/web-app.md) or [on the command line](docs/agent.md), and copy it to LinkedIn. Finding topics for you, learning your voice and posting directly are not built yet. The claim check has [scores and limits](docs/claim-test.md) you should know.

![The draft screen: each claim is marked as supported, not matching, not found, or your own words](docs/screens/app-draft.png)

*A real draft by a small local model, before the person settled anything. The red sentences are why the checks exist.*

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
- **Your words stay yours.** The agent may not invent an experience or an opinion for you.
- **Nothing is hidden.** You can see what went into each step, what came out, and what left your computer.
- **Free and local by default.** It runs on your own computer with a local model and no keys. Only searches and page visits leave it.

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
