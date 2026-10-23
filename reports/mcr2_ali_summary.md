# MCR 2: Ali Aljasim (Student A): document ingestion, extraction, stable ids, version handling

Branch `feature/week7-version-handling`. Tests: `cd extraction && pytest` gives **87 passed** (35 before this work). The detection suite is unchanged: **169 passed**.

## Week 6: robust ingestion, batch mode, version-handling design

**Built**

- **Hardened extraction** for PDF, DOCX and TXT/MD, with one fixture per case in `extraction/tests/fixtures/messy/` and tests in `tests/test_hardening.py`:
  - **Tables:** each row is one unit; the id column becomes the new `label` field; cells never merge.
  - **Nested clauses:** `3.1.2 a)` gives section `3.1` and label `3.1.2 a)`.
  - **Page breaks:** sentences run on across them; new `page_end` field; per-requirement page map.
  - **Headers and footers:** running headers, footers and page numbers are removed, now also in paginated TXT.
  - **Figures:** images are skipped, and per-page PDF failures become warnings. Captions are never requirements (decision and rationale in `reports/week6_batch_ingestion.md`).
  - **Hyphenation:** line-break hyphens are undone, keeping real compounds such as `door-release` in PDFs.
- Offsets stay exact after cleanup, and a raw-offset map (`raw_span`) points back to the original text.
- **Batch ingestion:** `python -m specflow_extract.ingest_batch <folders>`. A bad file never stops a run. Per-file JSONL/CSV logs (format, pages, requirements, time, warnings, exception type and message) and a summary are written to `logs/ingestion/`.
- **Design doc:** `docs/version_handling_design.md`.

**Batch ingestion results** (`reports/week6_batch_ingestion.md`)

| Run | Files attempted | Success | Failures | Requirements | Time per page |
|---|---|---|---|---|---|
| Group sample documents (7 files: PDF, DOCX, TXT) | 7 | **100%** | 0 | 78 | 1.5 ms warm (31 ms as logged, mostly one-off pypdf start-up) |
| Messy fixtures + deliberately bad files | 14 | 79% (11/14) | 3: corrupt PDF, scanned PDF (no text layer), truncated DOCX | 40 | 5.9 ms |

The gold set is still 12/12 with exact offsets. All three formats of the sample spec give identical ids.

## Week 7: version handling

**Built** (`specflow_extract/versioning.py`, CLI `python -m specflow_extract.version_diff OLD NEW`)

- **Layered one-to-one matching:**
  1. Exact match key: `unchanged`.
  2. Anchored on the same label, or the same section and ordinal: `modified`.
  3. Lexical similarity: `modified`, with `low_confidence` below 0.85.
  4. Leftovers: `added` / `removed`.
- `moved` marks requirements that broke the relative order (longest-increasing-subsequence check) or changed section.
- Thresholds live in `MatchConfig` and as CLI flags.
- **Stable ids:**
  - Modified and moved requirements keep their old id, even though the extractor's content hash changes.
  - Added requirements get an id that was never issued before (`IdLedger`), and removed ids are retired.
  - `--records-out` writes the new version's records with the kept ids and the new document's offsets and pages.
- **Diff output:** one change record per requirement (brief's format plus `match_method`, `moved`, `extracted_id`, `page_end`, `label`), schema `extraction/schemas/version_diff.schema.json`.
- **Flagging for traceability:** `flag_affected()` and `--handoff-out`. Findings (including pair findings) and test cases (directly, or through a flagged finding) linked to modified or removed requirements get `needs_review` and `stale_reason`. **Approved tests are flagged, never deleted or unapproved.** Findings and tests are read from detection's JSON exports or its SQLite DB, read-only. Schema: `version_handoff.schema.json`.
- **Spot-check pairs:** 3 pairs (PDF, TXT, DOCX) in `extraction/tests/fixtures/versions/`, each with an answer key.

**Match accuracy** (`reports/week7_version_spotcheck.md`)

| Pair | Accuracy |
|---|---|
| Door controller SRS (PDF) | 85.0% (17/20) |
| Campus parking SRS (TXT) | 100% (14/14) |
| Interface table (DOCX) | 100% (6/6) |
| **Overall** | **92.5% (37/40)** |

The only miss is a heavy rewording (similarity 0.57) that came out as removed plus added. My manual verdict column in the report is still to be filled in.

**End to end:** this used detection's real SQLite schema with the mock client. The diff flagged 4 findings and 7 tests, including the approved one, which stayed `approved`.

## Known limitations

- The ingestion sample set is small (7 team-made documents). It has not been run on third-party specifications yet.
- PDF tables need an id at the start of each row to be read row by row; there is no column-aware layout. Multi-column PDFs are read in pypdf's order. Scanned PDFs need OCR first.
- TXT line-break hyphenation of a real compound (`door-\nrelease`) is joined in `normalized_text`.
- Matching is lexical. Heavy rewordings below about 0.6 similarity become removed plus added. Unrelated sentences with shared boilerplate can score about 0.74, which is why anything below 0.85 is flagged low confidence. The threshold sweep suggests `anchor_threshold` of 0.55, but that is not adopted until real revisions are available.
- Split and merge are resolved as one modified match plus an added or removed record; there is no explicit split/merge link.
- Id protection across many versions needs the `--ledger` file to be kept with the document's outputs.
- Moving from v1 to v2 changes ids for requirements whose text started with a clause number or row id, because the label is no longer part of the text.

## What teammates need to know

Details are in `docs/integration_notes_versioning.md`; proposed schema additions are in `docs/schema_change_proposal_versioning.md`. No teammate code was changed.

- **Ahmed:**
  - PR #3's `FindingStore._reconcile_requirements` **deletes current findings and tests (including approved ones) for changed requirements and assigns no predecessor ids**. This conflicts with the agreed Week 7 behaviour (keep ids, flag, never delete approved tests).
  - Proposal: run `diff_versions` before the pipeline and turn the deletes into `needs_review` flags from the handoff JSON.
  - Show `low_confidence_match`, old and new text, and the new `label` and `page_end`.
- **Amyn:**
  - Please consider the optional `needs_review` / `stale_reason` / `stale_since_version` fields (contract v1.1.0, additive). Until then, flags live in the separate handoff file because the schemas set `additionalProperties: false`.
  - Record `text` no longer includes clause numbers or row ids; they are in `label`. Captions are no longer extracted.
- **Khalid:** `version_diff --similarity khalid` reuses your `similarity_score` if it is installed; any `(a, b) -> float` can be plugged in. Use `normalized_text` (hyphenation undone) for candidate pairs.
