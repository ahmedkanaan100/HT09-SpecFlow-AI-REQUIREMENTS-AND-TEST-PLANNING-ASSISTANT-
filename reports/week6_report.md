# Week 6 report: Ali Aljasim (Student A)

## Summary

Extraction now handles messy documents (tables, nested clauses, page breaks, headers/footers, figures, hyphenation). A new batch mode ingests whole folders and logs every failure without stopping. The version-handling design for Week 7 is written.

## Changes

### 1. Hardened extraction (PDF, DOCX, TXT/MD)

| Case | What changed |
|---|---|
| Tables | Each row is one unit. The ID column (`IF-02`) goes into a new `label` field, not into the text. Cells never merge. Markdown pipe tables are supported, and table header rows are no longer mistaken for headings. |
| Nested clauses | `3.1.2 a)` is split into section `3.1` and label `3.1.2 a)`. List items keep their clause number, and `; or` / `; and` tails are dropped. |
| Page breaks | A sentence that runs onto the next page is joined into one requirement. New `page_end` field; each requirement gets its own correct page (this fixed 2 items in the sample PDF that were on the wrong page). |
| Headers / footers | Repeated headers, footers and page numbers are removed from PDFs and now from paginated TXT files too. |
| Images / figures | Images are skipped, and a broken PDF page becomes a warning instead of a crash. Figure and table captions are never treated as requirements, even if they contain "shall/must/should". |
| Hyphenation | `require-` + `ment` becomes `requirement`. Real compounds such as `door-release` keep their hyphen in PDFs. |

Character offsets stay exact after all cleanup, and `raw_span()` maps them back to the original text.

### 2. Batch ingestion

`python -m specflow_extract.ingest_batch <folders>` ingests every supported file. One bad file never stops the batch. For each file it logs the format, page count, number of requirements, time taken, warnings, and any error (type and message). Logs and a summary go to `logs/ingestion/`.

### 3. Version-handling design

`docs/version_handling_design.md` covers how revisions are identified, the matching strategy and thresholds, the ID rules, the diff format, flagging for traceability, and edge cases.

## Results

| Run | Files | Success | Failures | Requirements | Time per page |
|---|---|---|---|---|---|
| Group sample documents | 7 | 100% | 0 | 78 | about 1.5 ms |
| Messy fixtures + bad files | 14 | 11 of 14 | 3 (corrupt PDF, scanned PDF, truncated DOCX) | 40 | 5.9 ms |

The 3 failures are deliberate test files and each one has a clear error message. The gold set still scores 12/12 with exact offsets. Details: `reports/week6_batch_ingestion.md`.

## Limitations

- The sample set is small (7 team-made documents).
- PDF tables are only read row by row when each row starts with an ID.
- Scanned PDFs need OCR first.
