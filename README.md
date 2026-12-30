# Social media agent

An open source web app that helps engineers and researchers write LinkedIn posts from their own work. It finds topics, asks a few questions, writes a draft, checks every outside claim against its source, and publishes only what you approve. You can open every step the agent takes.

> **Status: early.** The claim checker works ([scores and their limits](docs/claim-test.md)), and the whole way from an idea to an approved post works [on the command line](docs/agent.md). There is no web app yet.

![The draft screen: each claim is marked as supported, not matching, not found, or your own words](docs/screens/3-draft-and-check.png)

*A design picture with made-up content, not a working app.*

## What makes it different

- **Claims are checked, not trusted.** Each outside fact is matched to a real quote, or shown as wrong, not found or impossible to check.
- **Your words stay yours.** The agent may not invent an experience or an opinion for you.
- **Nothing is hidden.** You can see what went into each step, what came out, and what left your computer.
- **Free and local by default.** It is planned to run on your own computer with a local model and no keys.

## Read more

- [The agent on the command line](docs/agent.md)
- [Design](docs/design.md)
- [Build plan](docs/build-plan.md)
- Tests that chose the tools: [search](docs/research/search.md), [page readers](docs/research/page-readers.md), [Firecrawl](docs/research/firecrawl.md), [PDF readers](docs/research/pdf-readers.md)

## Development

```bash
uv sync
uv run pytest
```

MIT license.
