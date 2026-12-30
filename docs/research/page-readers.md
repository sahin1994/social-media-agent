# Trafilatura vs Crawl4AI, 2026-12-30
70 web pages from search.md (PDFs, LinkedIn and Instagram left out). Crawl4AI 0.9.7, Trafilatura 2.4.0. No bot-hiding features. Facts were fixed before running.

| | Pages read (200+ words) | Facts found | Middle page length | Typical time |
|---|---|---|---|---|
| Trafilatura, plain download | 61 of 70 | 50 of 51 | 870 words | 0.6 s |
| Crawl4AI, cleaned text | 61 of 70 | 50 of 51 | 1,298 words | 1.3 s |
| Crawl4AI, full text | 61 of 70 | 51 of 51 | 1,748 words | 1.3 s |

- score.py counts 52 facts. One ("pip install" on the Trafilatura GitHub page) was not in the page at all, so it is left out here.
- The same 9 pages failed for both: ACM, EUR-Lex, OpenReview (3), Ars Technica (2), Forbes, IEA. Eight showed a bot check or a refusal; EUR-Lex returned an empty page.
- A real browser gained no extra pages.
- Crawl4AI reports the first redirect code (303, 307) as its status, so do not treat that as a failure.
