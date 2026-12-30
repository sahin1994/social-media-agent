# Docling vs a simple PDF reader, 2026-12-30
8 PDFs (220 pages: 7 research papers, 1 NIST report) on an Apple M5 Pro. Docling 2.159.2, scanning (OCR) off. Simple reader: pypdfium2 5.16.1. Right answers were read by eye from 7 page images before seeing any output.

| | Docling | pypdfium2 |
|---|---|---|
| Table rows with label and numbers in order | 25 of 25 | 25 of 25 |
| Sentences in one piece | 12 of 12 | 11 of 12 |
| Table cells under the right heading | 15 of 15 | gives no table structure |
| Page number of each sentence | 12 of 12 | known, it reads page by page |
| Time for all 8 PDFs | about 60 s | 0.3 s |
| Size | 1.1 GB install + 0.5 GB models, 2.3 GB memory | a few MB |

- pypdfium2 cut one sentence where a footnote and a table came between two columns.
- Both turn 10 to the power 18 into "1018", which could make a claim check wrong.
- Docling lost the "Micro Accuracy" group name on one column heading and dropped a hyphen ("sequencealigned").
- Not tested: scanned PDFs.
- Two scoring mistakes were fixed after the first run (HTML tag pattern too greedy, one row label incomplete). No right answers were changed.
