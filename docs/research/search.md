# SearXNG search test, 2026-12-30
Image searxng/searxng 2026.12.29-66aa12c6f, one Mac, one home connection, one session. Correct sources were fixed before running.

| Run | Right source first | In top 3 | In top 10 | Typical time |
|---|---|---|---|---|
| 20 easy searches (round1) | 20 | 20 | 20 | 0.5 s |
| 20 hard, claim-style (round2) | 14 | 17 | 18 | 0.6 s |
| Same 20 hard, no Google (round3) | 14 | 16 | 17 | 1.0 s |

- Rounds 1 and 2 depended on the "google cse" engine, which uses another site's Google search ID (unofficial). DuckDuckGo asked for a CAPTCHA after 3 searches.
- Round 3: only Yahoo answered. Bing, Brave, DuckDuckGo and Qwant failed or refused.
- Tavily was not tested (needs a key).
- run.py imports `tests`: rename the set you want to tests.py. It expects SearXNG on 127.0.0.1:8890 with JSON turned on.
