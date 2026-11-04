# Weeks 6–7 report: Ali Aljasim (Student A)

Module: document ingestion, requirement extraction, stable IDs, version handling.
Branch `feature/extraction-module` (PR #5). Tests: **87 extraction tests passed** (35 before this work); the detection suite is unchanged at **169 passed**.

## Summary

- **Week 6:** extraction now handles messy documents (tables, nested clauses, page breaks, headers/footers, figures, hyphenation). A new batch mode ingests whole folders and logs every failure without stopping. All 7 sample documents ingested (78 requirements). The version-handling design is written.
- **Week 7:** version handling is implemented. Every requirement is classified as unchanged, modified, added or removed. IDs stay stable across versions, and findings and tests linked to changed requirements are flagged for review. Match accuracy on 3 revised document pairs is **92.5%**.
- **Open issue:** Ahmed's PR #3 deletes approved tests when a requirement changes, but the brief says to flag them instead. The team needs to decide which way to go.

---

# Week 6: robust ingestion, batch mode, version-handling design

## 1. Hardened extraction (PDF, DOCX, TXT/MD)

| Case | What changed |
|---|---|
| Tables | Each row is one unit. The ID column (`IF-02`) goes into a new `label` field, not into the text. Cells never merge, even without a final period. Markdown pipe tables and ID-prefixed PDF rows are supported, and table header rows (`ID Requirement Priority`) are no longer mistaken for headings. |
| Nested clauses | `3.1.2 a)` is split into section `3.1` and label `3.1.2 a)`. List items keep their clause number, `; or` / `; and` tails are dropped, and tab-indented wrapped lines are joined. |
| Page breaks | A sentence that runs onto the next page is joined into one requirement, even when the next page starts with a capital. New `page_end` field. Each requirement gets its own page from a page map, which fixed 2 list items in the sample PDF that were labelled p. 1 but are on p. 2. |
| Headers / footers | Repeated headers, footers and page numbers are removed from PDFs and now from paginated TXT files too. DOCX headers and footers are not body text. |
| Images / figures | Images are skipped, and a broken PDF page becomes a warning instead of a crash. **Decision:** a figure or table caption is never a requirement, even if it contains "shall/must/should". A caption labels a figure, and the normative statement belongs in the body; extracting it would create an untraceable duplicate. Skipped captions are counted and logged so a reviewer can check them. |
| Hyphenation | PDF: `require-` + `ment` becomes `requirement`, unless the hyphenated form appears elsewhere in the document (`door-release` is kept). TXT: the verbatim text is kept, and the normalized text and the ID use the joined word. |

Character offsets stay exact after all cleanup (`document_text[char_start:char_end] == source_text` is tested for every fixture), and `raw_span()` maps them back to the original text. One fixture per case is in `extraction/tests/fixtures/messy/`.

## 2. Batch ingestion

`python -m specflow_extract.ingest_batch <folders/files> [--recursive] [--log-dir logs/ingestion] [--report out.md]`

Every supported file is ingested, and one bad file never stops the batch. For each file it logs the format, page count, number of requirements, time taken, warnings, and any error (type and message). Each run writes `<run>.jsonl`, `<run>.csv` and `<run>_summary.json` to `logs/ingestion/`.

**Sample set:** the repo has no `data/samples/` folder, so I used the group's committed specifications: `extraction/samples/` (door controller SRS in PDF, DOCX and TXT), `docs/sample_srs.txt`, and `detection/samples/`. This set is small (7 documents) and should be re-run when a larger group set is shared.

### Run 1: group sample documents

| Metric | Value |
|---|---|
| Files found / attempted | 9 / 7 (2 `.json` files skipped as unsupported) |
| Successes / failures | **7 / 0 (100%)** |
| Requirements extracted | 78 |
| Avg time per file | 14.7 ms |
| Avg time per page | 31.1 ms as logged, mostly the one-off pypdf start-up (about 65 ms on the first file). Warm: **about 1.5 ms per page** |

| File | Format | Pages | Reqs | Time (ms) |
|---|---|---|---|---|
| `extraction/samples/door_controller_spec_v1.docx` | docx | - | 18 | 39.0 |
| `extraction/samples/door_controller_spec_v1.pdf` | pdf | 2 | 16 | 62.1 |
| `extraction/samples/door_controller_spec_v1.txt` | txt | - | 16 | 0.6 |
| `docs/sample_srs.txt` | txt | - | 12 | 0.5 |
| `detection/samples/sample_requirements.txt` | txt | - | 9 | 0.3 |
| `detection/samples/week7_spec_v1.txt` | txt | - | 3 | 0.1 |
| `detection/samples/week7_spec_v2.txt` | txt | - | 4 | 0.2 |

The gold set still scores 12/12 with exact offsets, and all three formats of the door controller spec give identical IDs.

### Run 2: messy fixtures and deliberately bad files

14 files attempted: **11 succeeded, 3 failed, 2 skipped**; 40 requirements; 5.9 ms per page.

| File | Error | Likely cause / fix |
|---|---|---|
| `corrupt.pdf` | not a readable PDF: Stream has ended unexpectedly | Damaged or truncated file. Re-export the PDF. |
| `scanned_image_only.pdf` | the PDF has no extractable text; run OCR first | Scanned document with no text layer. Run OCR first. |
| `truncated.docx` | not a readable .docx file: File is not a zip file | Incomplete download or copy. Re-save from Word. |

Skipped, not failed: `legacy.doc` (save as .docx) and `notes.rtf` (unsupported). `empty.txt` succeeds with the warning "no requirements found".

## 3. Version-handling design

`docs/version_handling_design.md` covers how a revision is identified, the matching strategy and thresholds, the ID rules, the diff format, flagging for traceability, and edge cases. It describes the Week 7 implementation as built.

---

# Week 7: version handling

## 1. Matching between versions

`python -m specflow_extract.version_diff OLD NEW` matches requirements in layers, one-to-one (an old requirement is never matched twice):

1. **Exact:** same text after normalizing case, spacing and punctuation. Result: `unchanged`.
2. **Anchored:** same document label (`IF-02`) with similarity of at least 0.60, or same section and position with similarity of at least 0.70. Result: `modified`.
3. **Similarity:** remaining pairs with similarity of at least 0.60. Result: `modified`.
4. **Leftovers:** unmatched old requirements are `removed`; unmatched new ones are `added`.

Any `modified` match below 0.85 similarity is marked `low_confidence`. Reordered or moved requirements stay `unchanged` and are marked `moved`. All thresholds are configurable (`MatchConfig` and CLI flags). Khalid's `similarity_score` can be used with `--similarity khalid` if it is installed.

## 2. Stable IDs

- Unchanged and modified requirements keep their old ID, even though the extractor's content hash changes.
- Added requirements get an ID that was never used before for that document.
- Removed IDs are retired and never reused (tracked by an ID ledger, `--ledger`).
- `--records-out` writes the new version's records with the kept IDs, pointing to the new document's pages and offsets.

## 3. Diff output and flagging

- One change record per requirement (ID, change type, method, similarity, low-confidence and moved flags, old/new text and location). Schema: `extraction/schemas/version_diff.schema.json`.
- Findings (including pair findings) and test cases linked to a modified or removed requirement are marked `needs_review`, with a reason and the triggering version. **Approved tests are flagged, never deleted or unapproved.**
- A handoff JSON (`--handoff-out`) lists the affected finding, test and approved-test IDs per requirement for Ahmed's traceability module. Schema: `version_handoff.schema.json`. The detection database is only read, never changed.

## 4. Match accuracy

Three revised document pairs, each with unchanged, modified, added, removed and moved requirements, are in `extraction/tests/fixtures/versions/`. Each has an answer key written from the edits made, not from the tool's output.

| Pair | Format | Accuracy* |
|---|---|---|
| Door controller SRS | PDF | 85.0% (17/20) |
| Campus parking SRS | TXT | 100% (14/14) |
| Interface table | DOCX | 100% (6/6) |
| **Overall** | | **92.5% (37/40)** |

\* Correct key rows / (key rows + diff rows that the key does not contain), so a wrong pairing counts against the tool for both the missed row and each spurious row.

**The one miss:** "The dashboard shall load quickly." was reworded to "The dashboard shall load within 3 seconds of operator login.". Its similarity is 0.57, below both thresholds, so it came out as removed plus added. Nothing is lost: the old findings and tests are flagged `requirement_removed`, and the new text gets fresh analysis.

**Threshold sensitivity (same pairs):**

| match | low | anchor | Total |
|---|---|---|---|
| **0.85** | **0.60** | **0.70** (default) | 37/40 (92%) |
| 0.85 | 0.60 | 0.55 | 38/38 (100%) |
| 0.85 | 0.50 | 0.70 | 38/38 (100%) |
| 0.90 | 0.60 | 0.70 | 37/40 (92%) |
| 0.85 | 0.70 | 0.80 | 35/44 (80%) |

I kept the defaults. These are pairs I wrote myself, so tuning to them would be overfitting, and two unrelated requirements can score 0.74 ("log all events" vs "lock all doors"). Re-check on real revisions of group documents.

**End-to-end check:** I ran Amyn's pipeline (offline mock client) on door controller v1, approved one test in its database, then ran the diff against v2. It flagged 4 findings and 7 tests, including the approved one, which stayed `approved`. One test was caught only through its pair finding.

---

# Integration notes for teammates

No teammate code was changed. Details: `docs/integration_notes_versioning.md`; proposed schema additions: `docs/schema_change_proposal_versioning.md`.

- **Ahmed:** PR #3's `FindingStore._reconcile_requirements` deletes current findings and tests (including approved ones) for changed requirements and gives edited requirements new IDs. This conflicts with the brief (keep IDs, flag, never delete approved tests). Proposed fix: run `diff_versions` before the pipeline and turn the deletes into `needs_review` flags from the handoff JSON. Show the low-confidence flag, old and new text, and the new `label` and `page_end` fields.
- **Amyn:** the finding and test-case schemas forbid extra fields, so flags live in the separate handoff file for now. Proposed: optional `needs_review`, `stale_reason` and `stale_since_version` fields (additive, contract v1.1.0). Record `text` no longer includes clause numbers or row IDs (they are in `label`), and captions are no longer extracted.
- **Khalid:** `--similarity khalid` reuses your `similarity_score` with no hard dependency. Use `normalized_text` (hyphenation undone) for candidate pairs.

# Known limitations

- The ingestion sample set is small (7 team-made documents).
- PDF tables are only read row by row when each row starts with an ID. Multi-column PDFs follow pypdf's reading order. Scanned PDFs need OCR first.
- TXT line-break hyphenation of a real compound (`door-\nrelease`) is joined in the normalized text.
- Matching is word-based: heavy rewordings below about 0.6 similarity become removed plus added.
- Split and merged requirements are handled as one modified match plus an added or removed record, with no explicit link.
- Keeping retired IDs from coming back across many versions needs the ledger file to be saved.
- Requirements whose text used to start with a clause number or row ID get new IDs once, because that prefix moved to `label`.

---

# Appendix: spot-check tables

The *Expected* column compares each row with the answer key. **Fill in the "Ali's verdict" column** (correct / incorrect) for the manual check.

### Door controller SRS (PDF): `door_controller_spec_v1.pdf` -> `door_controller_spec_v2.pdf`

Edits: relay 500 to 300 ms; alarm source "tamper switch" replaced by "door left unlocked outside business hours"; (b) now notifies the building manager too; the dashboard-display requirement moved from 2.2 to 3; "load quickly" reworded; "keep the last 1000 events" deleted; firmware-update requirement added.
Summary: 11 unchanged, 2 modified (1 low confidence), 3 added, 3 removed, 1 moved.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-6D5B7500B0` | modified | anchored | 0.97 | The access controller shall energize the door-release relay within 500 ms of receiving a … | The access controller shall energize the door-release relay within 300 ms of receiving a … | correct |  |
| 2 | `REQ-03F205B99E` | unchanged | exact | 1.00 | The access controller shall log every badge read. | The access controller shall log every badge read. | correct |  |
| 3 | `REQ-8BEBF54678` | unchanged | exact | 1.00 | The access controller shall reject badges that are not in the allow-list. | The access controller shall reject badges that are not in the allow-list. | correct |  |
| 4 | `REQ-D24B79BF41` | unchanged | exact | 1.00 | The gateway shall forward events to the server. | The gateway shall forward events to the server. | correct |  |
| 5 | `REQ-B2254FBE6E` | unchanged | exact | 1.00 | The server must acknowledge them within 2 seconds. | The server must acknowledge them within 2 seconds. | correct |  |
| 6 | `REQ-E4E3A8CA6F` | unchanged | exact | 1.00 | The system shall support the following alarm sources: door forced open. | The system shall support the following alarm sources: door forced open. | correct |  |
| 7 | `REQ-51B24C195B` | unchanged | exact | 1.00 | The system shall support the following alarm sources: door held open longer than 30 secon… | The system shall support the following alarm sources: door held open longer than 30 secon… | correct |  |
| 8 | `REQ-43F6557A71` | added | - | - | - | The system shall support the following alarm sources: door left unlocked outside business… | correct |  |
| 9 | `REQ-1D568CE899` | unchanged | exact | 1.00 | On an alarm the system shall sound the local buzzer. | On an alarm the system shall sound the local buzzer. | correct |  |
| 10 | `REQ-C3B5F222B6` | modified (low conf.) | similarity | 0.66 | On an alarm the system shall notify the security desk. | On an alarm the system shall notify the security desk and the building manager. | correct |  |
| 11 | `REQ-6F7C943700` | unchanged | exact | 1.00 | On an alarm the system shall record the event with a timestamp. | On an alarm the system shall record the event with a timestamp. | correct |  |
| 12 | `REQ-267756399C` | unchanged | exact | 1.00 | The system shall encrypt all badge data in transit using TLS 1.2 or later. | The system shall encrypt all badge data in transit using TLS 1.2 or later. | correct |  |
| 13 | `REQ-61E31BA093` | added | - | - | - | The dashboard shall load within 3 seconds of operator login. | incorrect (not in key) |  |
| 14 | `REQ-08E7DB5EDF` | unchanged | exact | 1.00 | The controller must resume normal operation within 60 s after a power loss. | The controller must resume normal operation within 60 s after a power loss. | correct |  |
| 15 | `REQ-DC303471C4` | unchanged (moved) | exact | 1.00 | The dashboard should display active alarms, e.g. door forced open, in red. | The dashboard should display active alarms, e.g. door forced open, in red. | correct |  |
| 16 | `REQ-6ACB337449` | added | - | - | - | The controller shall support signed firmware updates over the network. | correct |  |
| 17 | `REQ-27A1B4278A` | removed | - | - | The system shall support the following alarm sources: tamper switch on the reader housing. | - | correct |  |
| 18 | `REQ-805ED86514` | removed | - | - | The dashboard shall load quickly. | - | incorrect (not in key) |  |
| 19 | `REQ-E8E4B72630` | removed | - | - | It should keep the last 1000 events in non-volatile memory. | - | correct |  |

### Campus parking SRS (TXT): `parking_srs_v1.txt` (= docs/sample_srs.txt, Version 1.0) -> `parking_srs_v2.txt`

Edits: the password-reset requirement moved to the top of 2.1; lockout after five changed to three failures; card payment deleted; export reworded; renewal reminder added; 500 changed to 1000 users; new 3.3 Security section with a salted-hash requirement.
Summary: 8 unchanged, 3 modified, 2 added, 1 removed, 1 moved. The doc_id `srs-gold-01` comes from the `Document:` header line.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-D06C965237` | unchanged (moved) | exact | 1.00 | Users must be able to reset their password from the login page. | Users must be able to reset their password from the login page. | correct |  |
| 2 | `REQ-41DF45163F` | unchanged | exact | 1.00 | The system shall allow students to register using their university email address. | The system shall allow students to register using their university email address. | correct |  |
| 3 | `REQ-2C66FA145B` | unchanged | exact | 1.00 | The system shall log all failed login attempts. | The system shall log all failed login attempts. | correct |  |
| 4 | `REQ-2DF769ECEA` | modified | similarity | 0.91 | The system shall lock the account after five consecutive failures. | The system shall lock the account after three consecutive failures. | correct |  |
| 5 | `REQ-9BE6F06AC5` | unchanged | exact | 1.00 | The system shall generate a digital permit within 10 seconds of a successful payment. | The system shall generate a digital permit within 10 seconds of a successful payment. | correct |  |
| 6 | `REQ-C489CDC699` | unchanged | exact | 1.00 | The system shall email a copy of the permit to the student. | The system shall email a copy of the permit to the student. | correct |  |
| 7 | `REQ-D06E2C9733` | modified | similarity | 0.89 | The administrator should be able to export the list of active permits to a CSV file. | The administrator should be able to export the list of active and expired permits to a CS… | correct |  |
| 8 | `REQ-0B1D0A2C5D` | added | - | - | - | The system shall send a renewal reminder to the student 14 days before a permit expires. | correct |  |
| 9 | `REQ-EC87B8E3C1` | unchanged | exact | 1.00 | The system shall respond to permit lookup requests within 2 seconds for 95% of requests. | The system shall respond to permit lookup requests within 2 seconds for 95% of requests. | correct |  |
| 10 | `REQ-F372D9EFC1` | modified | anchored | 0.93 | The SYSTEM SHALL support at least 500 concurrent users. | The SYSTEM SHALL support at least 1000 concurrent users. | correct |  |
| 11 | `REQ-7C16DD4CF3` | unchanged | exact | 1.00 | The interface should be easy to use. | The interface should be easy to use. | correct |  |
| 12 | `REQ-7B4B4468A7` | unchanged | exact | 1.00 | All pages must meet WCAG 2.1 AA accessibility guidelines. | All pages must meet WCAG 2.1 AA accessibility guidelines. | correct |  |
| 13 | `REQ-DA822AF50F` | added | - | - | - | All passwords shall be stored using a salted hash. | correct |  |
| 14 | `REQ-9B364D028F` | removed | - | - | The system shall support permit payment by credit card and debit card. | - | correct |  |

### Interface table (DOCX): `interface_spec_v1.docx` -> `interface_spec_v2.docx`

Requirements in a table with an id column (`IF-01` …). Edits: the IF-04 row moved to the top; IF-02 reworded; IF-03 deleted; IF-05 added.
Summary: 3 unchanged, 1 modified (low confidence), 1 added, 1 removed, 1 moved. Row 3 shows the label anchor: the rewording scores only 0.63, but the shared `IF-02` label pairs it.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-F5589B6C8D` | unchanged (moved) | exact | 1.00 | The controller shall expose a REST status endpoint. | The controller shall expose a REST status endpoint. | correct |  |
| 2 | `REQ-5038D9A3C5` | unchanged | exact | 1.00 | The controller shall support OSDP v2 readers. | The controller shall support OSDP v2 readers. | correct |  |
| 3 | `REQ-3651981C75` | modified (low conf.) | anchored | 0.63 | The controller shall obtain its address by DHCP. | The controller shall obtain its IPv4 address via DHCP and fall back to a static address. | correct |  |
| 4 | `REQ-C92294DC69` | added | - | - | - | The controller shall support Power over Ethernet. | correct |  |
| 5 | `REQ-AAD0AB155B` | unchanged | exact | 1.00 | The controller shall report interface faults to the server. | The controller shall report interface faults to the server. | correct |  |
| 6 | `REQ-9222F5E03C` | removed | - | - | Reader cables must not exceed 100 m. | - | correct |  |

### Manual verdict summary (fill in)

| Pair | Rows | Ali: correct | Ali: incorrect | Notes |
|---|---|---|---|---|
| Door controller | 19 | | | |
| Campus parking | 14 | | | |
| Interface table | 6 | | | |
