# Decisions

What was chosen, and the test or reason behind it. The tool tests were run on 30 December 2026 on one Mac with one home connection.

## The agent

| Decision | Why |
|---|---|
| A fixed order of steps, with one place where the model chooses | Most of the work has a known order. One choice point is easy to limit, to test and to watch |
| One agent, no helper agents | There is one local model, so helpers would only wait for each other |
| No vector database | A post uses at most five sources. Finding the best passages by their words is instant and can be repeated exactly |
| A small local model | Free and private. The [claim test](results.md) came first, before anything else was built, to see whether that is good enough |
| A second person decides, not a second model | The model that checks can be wrong too, so every doubt is shown to you with its quote |

## The tools

**Web search: SearXNG, with Yahoo behind it and Tavily as an option with a key.** The right source came first for 20 of 20 easy searches and 14 of 20 hard ones. Without Google it was still in the top three for 16 of 20 hard ones. After about 60 searches in 30 minutes Google refused, so past searches are saved and a refused search is shown as refused.

**Web pages: Trafilatura.** A real browser read no page more.

| | Pages read | Facts found | Typical time |
|---|---|---|---|
| Trafilatura | 61 of 70 | 50 of 51 | 0.6 s |
| Crawl4AI, full text | 61 of 70 | 51 of 51 | 1.3 s |
| Firecrawl on this computer, full text | 60 of 70 | 51 of 51 | 2.4 s |

**PDFs: pypdfium2.** It needs a few megabytes and read 8 PDFs in 0.3 seconds. Docling took about a minute and 1.6 GB, and is better only for tables: it kept 15 of 15 cells under the right heading, and pypdfium2 gives no table structure.

**Editor: the open source core of Tiptap.** It knows paragraphs and line breaks here, nothing else. The AI parts of similar editors are paid or have a license that does not fit MIT.

## Posting to LinkedIn

You copy the text and post it yourself. To post directly, each person would need a developer app, a LinkedIn Page to attach it to and a privacy policy address, and the access ends after 60 days. That is a lot of work to save one paste.

Liking, commenting and mass messages will not be built. LinkedIn does not allow them.
