# Version handling: design (Ali Aljasim, extraction module)

Status: implemented in Week 7 (`extraction/specflow_extract/versioning.py`, CLI `python -m specflow_extract.version_diff`). This page describes the implementation as built. Where it differs from the Week 6 plan, the difference is noted.

## 1. Is the new file a revision of an old one?

A document's identity is its `doc_id`, written on every requirement record. It is taken from the first source in this list that gives one:

1. **User selection:** `--doc-id <id>` (CLI), or the UI asking "is this a new version of *X*?".
2. **The document's own id:** a `Document: SRS-GOLD-01` line near the top.
3. **File name without its version suffix:** `spec_v2.pdf`, `spec-rev3.docx` and `Spec v4.txt` all become `spec`.

`version_diff` refuses (exit code 2) to compare two files whose `doc_id`s differ, unless `--doc-id` or `--same-document` is given. The version label comes from `--version`, a `Version: 2.0` line, or the file name (`_v2`).

## 2. Matching old and new requirements

Requirements are compared on `normalized_text`. For two pieces of split compound requirements, they are compared on `source_text`, because list items share their lead-in and would otherwise all look alike. Every layer is **one-to-one and greedy by score**: the highest score wins, and ties go to the same section, then to the closest position. An old requirement is never matched twice.

| Layer | Rule | Result |
|---|---|---|
| 1. Exact | Same *match key*: case, whitespace, quotes/dashes and punctuation normalized (`TLS 1.2` stays one token) | `unchanged` |
| 2. Anchored | Same document label (`IF-02`, `3.1.2 a)`) with similarity >= `low_threshold`, **or** same section and same ordinal within it with similarity >= `anchor_threshold` | `modified` |
| 3. Similarity | Any remaining pair with similarity >= `low_threshold` | `modified` |
| 4. Leftovers | Unmatched old: `removed`. Unmatched new: `added` | |

`low_confidence: true` is set on every `modified` match whose similarity is below `match_threshold`.

**Similarity** is the mean of the character-level and word-level `difflib` ratios of the match keys. The word-level part stops boilerplate like "The system shall..." from making unrelated sentences look alike. Any `(a, b) -> float` function can be plugged in: `MatchConfig(similarity=...)`, or `--similarity khalid` to use Khalid Kanaan's `candidate_detection.similarity_score` if it is installed. There is no hard dependency on detection, and no embeddings, because none exist in the repo yet.

**Thresholds** (`MatchConfig`, CLI flags):

| Name | Default | Rationale |
|---|---|---|
| `match_threshold` | 0.85 | Number or unit edits (`500 ms` to `300 ms`: 0.97; `500` to `1000 users`: 0.93) sit well above it. |
| `low_threshold` | 0.60 | Below it, lexical similarity no longer tells a reword from a replacement. On the spot-check pairs, real replacements score 0.17–0.35. |
| `anchor_threshold` | 0.70 | A position anchor is weaker evidence than a shared label. Two unrelated requirements in the same slot can still score about 0.74 (`log all events` vs `lock all doors`), so anchored matches below 0.85 are flagged `low_confidence`. |

The Week 7 spot check (`reports/week7_version_spotcheck.md`) includes a threshold sweep. The defaults are kept until revisions of real group documents are available.

**Moved:** a matched requirement is `moved` when its section changed, or when it falls outside the longest run of matches that kept their relative order. Moved requirements stay `unchanged` (or `modified`), and both positions are recorded. Inserting or deleting a requirement shifts positions but does not mark its neighbours as moved.

## 3. Id rules

- `unchanged` and `modified`: the **old id is kept**. The extractor's content-hash id (`sha1(doc_id | section | text)`) would change on any edit or section move, so the diff overrides it. It records the hash as `extracted_id`, and `id_map` maps extracted to kept ids.
- `added`: the extractor's id, unless that id was **ever** issued for this document. In that case it gets the next free `-<n>` suffix. Example: a deleted requirement that returns word for word in v3 would hash to its retired id; it gets `REQ-…-2` instead.
- `removed`: the id is retired and never reused.
- The **id ledger** (`--ledger spec.ids.json`, class `IdLedger`) records every id issued per document, with its first and last version and retired status. Without a ledger, only the ids in the old version are protected.
- The new version's records (`--records-out`) are the extractor's records with the kept ids. `version`, `page`/`page_end`, `section`, `label` and `char_start`/`char_end` all point into the **new** document. Use these records as the old side of the next diff.

## 4. Diff output

There is one change record per requirement, plus an envelope (`diff_format_version` 1.0.0, `doc_id`, `old_version`, `new_version`, thresholds, summary counts, `id_map`, `retired_ids`):

```json
{"requirement_id": "REQ-6D5B7500B0", "change_type": "modified", "match_method": "anchored",
 "old_version": "v1", "new_version": "v2", "old_text": "...500 ms...", "new_text": "...300 ms...",
 "similarity": 0.97, "low_confidence": false, "moved": false, "extracted_id": "REQ-<hash of the new text>",
 "old_location": {"page": 1, "page_end": 1, "section": "2.1", "section_title": "Access Control", "label": null,
                  "char_start": 277, "char_end": 389, "position": 0},
 "new_location": {"page": 1, "page_end": 1, "section": "2.1", "...": "..."}}
```

The v1.0.0 contract has no place for version or change information. The diff is a **new, separate shape** owned by extraction. It does not edit the requirement, finding or test-case schemas. The additions it would need are proposed in `docs/schema_change_proposal_versioning.md`.

## 5. Flagging findings and approved tests (handoff to Ahmed Kanaan)

`flag_affected(diff, findings, test_cases)` is a pure function: it never deletes anything or changes any status. For every `modified` or `removed` requirement it flags:

- **findings** whose `requirement_id` **or** `related_requirement_id` is that requirement (pair findings belong to both);
- **test cases** whose `requirement_id` is that requirement, or whose `finding_id` is a flagged finding.

Each flag carries `needs_review: true`, `stale_reason` (`requirement_modified` or `requirement_removed`), `triggered_by_version`, `low_confidence_match`, and the item's current `status`. **Approved tests are flagged, never unapproved.** The handoff JSON (`--handoff-out`) also lists, per changed requirement, the finding ids, test ids and approved test ids. The CLI reads findings and tests from detection's JSON exports or opens its SQLite file read-only (`--db`). How traceability should consume this, and how it conflicts with the current `FindingStore`, is covered in `docs/integration_notes_versioning.md`.

## 6. Edge cases

| Case | Handling |
|---|---|
| Re-ordered requirements | `unchanged`, `moved: true` (only the ones that broke the order) |
| Moved to another section | `unchanged`, `moved: true`; the id is kept even though its hash changed |
| One requirement split into two | The better-matching piece is `modified` or `unchanged` and keeps the id; the other is `added` |
| Two merged into one | The better match is `modified` and keeps its id; the other is `removed` (its findings and tests are flagged) |
| Heavy rewording (`load quickly` to `load within 3 s of login`, similarity 0.57) | `removed` + `added` with the defaults: a known limit of lexical matching. A shared label or a lower `anchor_threshold` catches it |
| Duplicated sentence | Exact matching pairs duplicates by section, then position |
| Empty or heading-only text, empty new document | No crash: empty texts match each other as `unchanged`; an empty new version marks everything `removed` |
| Renumbered sections | Labels and slots no longer anchor; exact and similarity layers still match |
