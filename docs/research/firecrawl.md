# Firecrawl, run locally, 2026-12-30
Same 70 pages and 40 searches as page-readers.md and search.md. Official images, memory limits lowered (3 GB main service, 1.5 GB browser), SearXNG underneath for search.

| | Pages read | Facts found | Middle page length | Typical time | Slowest |
|---|---|---|---|---|---|
| Trafilatura (same session) | 61 of 70 | 50 of 51 | 870 words | 0.7 s | 3 s |
| Firecrawl, main text | 61 of 70 | 50 of 51 | 1,119 words | 2.5 s | 30 s |
| Firecrawl, full text | 60 of 70 | 51 of 51 | 1,920 words | 2.4 s | 32 s |

- Read all 8 PDFs (text quality not checked, and no other tool was tried on them).
- Used about 1.7 GB of memory when measured, with 5 services plus SearXNG.
- Same blocked sites as the other tools.
- Search: 20 of 20 easy searches first. Hard searches are not a fair score: only 7 returned the right source because Google began refusing SearXNG (too many requests), roughly 60 searches after the first one that day, over about 30 minutes. DuckDuckGo asked for a CAPTCHA on almost every search.
