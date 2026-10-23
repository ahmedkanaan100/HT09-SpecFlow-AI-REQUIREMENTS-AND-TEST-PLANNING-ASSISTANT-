# Week 7 report: Ali Aljasim (Student A)

## Summary

Version handling is implemented. Given an old and a new version of a document, every requirement is classified as unchanged, modified, added or removed. IDs stay stable across versions, and findings and tests linked to changed requirements are flagged for review.

## Changes

### 1. Matching between versions

`python -m specflow_extract.version_diff OLD NEW` matches requirements in layers, one-to-one:

1. **Exact:** same text after normalizing case, spacing and punctuation. Result: `unchanged`.
2. **Anchored:** same document label (`IF-02`), or same section and same position. Result: `modified`.
3. **Similarity:** remaining pairs with similarity of at least 0.60. Result: `modified`, marked low-confidence below 0.85.
4. **Leftovers:** unmatched old requirements are `removed`; unmatched new ones are `added`.

Reordered or moved requirements stay `unchanged` and are marked `moved`. All thresholds are configurable.

### 2. Stable IDs

- Unchanged and modified requirements keep their old ID.
- Added requirements get a new ID that was never used before.
- Removed IDs are retired and never reused (tracked by an ID ledger).
- The new version's records point to the new document's pages and offsets.

### 3. Flagging findings and tests

Findings and test cases linked to a modified or removed requirement are marked `needs_review`, with a reason and the version that triggered it. Approved tests are flagged but never deleted or unapproved. A handoff JSON lists the affected IDs per requirement for Ahmed's traceability module. The detection database is only read, never changed.

### 4. Test pairs and tests

- 3 revised document pairs (PDF, TXT, DOCX), each with unchanged, modified, added, removed and moved requirements, plus an answer key.
- Unit tests for every case in the brief. All tests pass: 87 extraction, 169 detection.

## Results

| Pair | Accuracy |
|---|---|
| Door controller (PDF) | 85% (17/20) |
| Campus parking SRS (TXT) | 100% (14/14) |
| Interface table (DOCX) | 100% (6/6) |
| **Overall** | **92.5% (37/40)** |

The only miss was a heavy rewording ("load quickly" became "load within 3 seconds of operator login"), which came out as removed plus added. Details: `reports/week7_version_spotcheck.md`.

An end-to-end check against detection's real database flagged 4 findings and 7 tests, including an approved test, which stayed approved.

## Open issue

Ahmed's PR #3 deletes approved tests when a requirement changes, but the brief says to flag them instead. The team needs to decide which way to go. A proposed fix is in `docs/integration_notes_versioning.md`.

## Limitations

- Matching is word-based, so heavy rewordings can be missed.
- Keeping retired IDs from coming back across many versions needs the ledger file to be saved.
- Adding version flags to findings and tests directly needs Amyn to accept the schema proposal (`docs/schema_change_proposal_versioning.md`).
