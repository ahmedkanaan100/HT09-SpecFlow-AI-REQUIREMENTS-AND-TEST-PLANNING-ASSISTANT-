# extraction/ - Ali Aljasim module (document -> requirement records)

Part of **HT09: SpecFlow**. Takes a `.pdf`, `.docx`, `.txt` or `.md` specification and outputs one JSON record per requirement, in the input format of Amyn Jiwani's detection module (`../detection`).

```
spec.pdf / .docx / .txt ─> reader (text + headings, pages) ─> sentences ─> shall/must/should? ─> split compounds ─> stable ids ─> JSON
                                                                                                                   │
                                          detection/  (scripts/run_pipeline.py --document, or POST /api/analyze) <─┘
```

## Quick start

```bash
# from the repo root, with the same virtualenv as detection/
pip install -r detection/requirements.txt          # installs this package too (-e ../extraction)

python -m specflow_extract extraction/samples/door_controller_spec_v1.pdf -o out/spec.requirements.json
python -m specflow_extract spec.docx --text-out out/spec.txt     # also write the text the offsets refer to
python -m specflow_extract notes.txt --array                     # bare array instead of the envelope
python extraction/scripts/extract.py spec.pdf                     # same CLI, no install needed

# score against the hand-labelled gold set
python extraction/scripts/evaluate.py --doc docs/sample_srs.txt --gold docs/gold_set.json

# tests (no network, no API key)
cd extraction && pytest
```

From Python: `from specflow_extract import extract_file, extract_bytes` → `ExtractionResult` (`.records`, `.document_text`, `.to_dict()`).

## Output

```json
{
  "schema_version": "1.1.0", "extractor_version": "extract_v1",
  "source_doc": "door_controller_spec_v1.pdf", "doc_id": "door_controller_spec", "version": "v1",
  "document_sha256": "…", "offsets": "…", "stats": { "requirements": 16, "compound_split": 3, … },
  "requirements": [
    {
      "requirement_id": "REQ-03F205B99E",
      "text": "The access controller shall log every badge read.",
      "source_text": "The access controller shall log every badge read",
      "source_doc": "door_controller_spec_v1.pdf",
      "version": "v1",
      "page_section": "p. 1, 2.1 Access Control",
      "char_start": 390, "char_end": 438,
      "page": 1, "section": "2.1", "section_title": "Access Control",
      "modal": "shall",
      "normalized_text": "The access controller shall log every badge read.",
      "split": { "group": "G-D8C09DB7", "index": 1, "count": 2, "reason": "multiple_modals" }
    }
  ]
}
```

Detection's loaders accept this envelope or a bare array (`--array`). The schema is `schemas/requirement.schema.json`, mirrored at `detection/schemas/upstream/requirement.schema.json`. A real output for the sample PDF is committed at `samples/door_controller_spec_v1.requirements.json`. A test fails if it drifts from what the extractor produces.

| Field | Rule |
|---|---|
| `source_text` | Verbatim slice: `document_text[char_start:char_end] == source_text`, always. |
| `text` | What detection analyses. Equals `source_text` unless `split` is set. A split piece gets the self-contained statement (subject or lead-in restored), because a fragment such as `door forced open` has no modal verb and detection would skip it as a heading. |
| `char_start` / `char_end` | Unicode code points into the **document text**. For `.txt`/`.md` that is the decoded file itself. The exception is a paginated text export (form feeds) with running headers/footers: those lines are removed. For `.docx`, it is one line per paragraph or table cell. For `.pdf`, it is one line per paragraph, with headers/footers removed and wrapped lines joined. `--text-out` writes this text. `ExtractionResult.raw_span()` maps offsets back to the raw text (the file, or pypdf's text layer). |
| `page` / `page_end` | First and last page of the requirement (they differ when a sentence runs on across a page break). PDF: always. DOCX: only when Word saved page-break markers (otherwise `null`). TXT: only with form feeds. |
| `section`, `section_title` | From numbered headings (`3.2 Logging`, `## 4 Interfaces`, `Section 4: …`), Word heading styles (auto-numbering reconstructed), or short title lines. A table's header row (`ID  Requirement  Priority`) is not a heading. |
| `label` | The document's own label, kept out of `text` and the id: a table's id column or a row prefix (`IF-02`, `SR-01`), or a numbered clause (`3.1.2`, `3.1.2 a)`). `null` otherwise. |
| `version` | Precedence: `--version`, then a `Version: 1.0` line near the top of the document, then the file name (`spec_v2.pdf` → `v2`), then `v1`. |

## Source highlighting (Week 8)

Every record carries `highlight`, one entry per page it touches. The envelope carries `pages` and `document_length`.

```json
"highlight": [
  { "page": 1, "char_start": 113, "char_end": 176, "page_char_start": 113, "page_char_end": 176, "boxes": [[72.0, 154.0, 337.7, 164.0]] },
  { "page": 2, "char_start": 176, "char_end": 182, "page_char_start": 0,   "page_char_end": 6,   "boxes": [[72.0, 74.0, 108.1, 84.0]] }
]
"pages": [ { "page": 1, "char_start": 0, "char_end": 176, "width": 612.0, "height": 842.0 }, ... ]
```

| Field | Use it to |
|---|---|
| `char_start`/`char_end` | Highlight in the extracted text (`--include-text` or `--text-out`). Joining the spans gives `source_text`. |
| `page_char_start`/`page_char_end` | Highlight inside one page's text (`document_text[pages[i].char_start:pages[i].char_end]`). `null` without pages. |
| `boxes` | **PDF only**: one `[x0, top, x1, bottom]` rectangle per printed line, in PDF points with the origin at the page's **top-left**. Overlay on a rendered page with `scale = rendered_width / pages[i].width`. Headers/footers are never boxed. `null` for DOCX/TXT and for rotated pages. |

- Offsets are **Unicode code points**. In JavaScript use `Array.from(text).slice(start, end).join("")`. Slicing a JS string directly is off by one after every emoji or other non-BMP character (`tests/fixtures/edge/unicode.txt`).
- A UTF-8 BOM is not counted, which matches the browser's `TextDecoder`. CRLF is kept, so offsets still point into the file.
- Boxes come from pypdf's text-show positions plus Helvetica/font glyph widths. They are accurate to about a character (no kerning). Offset MediaBoxes and scaled text matrices are handled (`tests/fixtures/edge/geometry_*.pdf`).
- A list item from a lead-in (`- door forced open`) highlights only the item, because that is its `source_text`. The lead-in is a separate span in the document.

## Requirement detection

- A sentence is a requirement if it uses **shall**, **must** or **should** as a verb (case-insensitive). `will`/`may` are not requirement keywords.
- Excluded: questions (`Should the controller log failed reads?`, as found in review drafts; a `?` inside quotes does not end a sentence), notes/examples/rationale (`Note: …`), and modal verbs that are *mentioned* rather than used (`"shall" denotes a mandatory requirement`, `use shall for mandatory behaviour`, a heading such as `4 Shall Statements Summary`).
- Sentences are split on `.!?`, but not after abbreviations (`e.g.`, `i.e.`, `Fig.`…), initials (`J. Smith`) or inside numbers (`TLS 1.2`). Wrapped lines are joined: in PDFs by line width, and in text files when the next line starts in lower case. Across a page break, an unfinished sentence continues even when the next page starts with a capital.
- Figure/table captions (`Figure 1: …`, `Table 2 - …`, Word *Caption* style) are **never** requirements, even with a modal verb. A caption labels a figure; the normative statement belongs in the body. They are counted in `stats.captions_skipped`.
- Tables: each row is one unit. Cells never merge, and the id cell becomes `label`. Markdown pipe tables are supported. Line-break hyphenation (`require-`/`ment`) is undone in PDFs, where a compound that appears elsewhere with its hyphen is kept, and in `normalized_text`.

## Compound requirements

Each piece becomes its own record, sharing a `split.group`:

| Pattern | Example | Pieces |
|---|---|---|
| Second modal starting a new clause (`and`, `, and`, `;`, `but`, `while`) | `…shall log every read and shall reject unknown badges.` | `The controller shall log every read.` / `The controller shall reject unknown badges.` |
| Inline enumeration after the modal | `…shall: (a) sound the buzzer; (b) notify the desk; and (c) record the event.` | one per item, lead-in restored |
| Lead-in ending in `:` followed by list items | `The system shall support the following alarm sources:` + bullets | one per bullet, `"<lead-in>: <item>"` |

Not split on purpose: one modal with a list of objects (`shall support payment by credit card and debit card`), a modal in a subordinate clause (`shall ensure that users who must reset…`), and alternatives (`(a) badge; or (b) PIN`).

## Stable ids

`requirement_id = "REQ-" + sha1(doc_id | section | normalized text)[:10]` (upper-case hex). A repeat of the same sentence in the same section gets `-2`, `-3`, and so on.

- `doc_id` is the document's own id when its header declares one (`Document: SRS-GOLD-01`). Otherwise it is the file name without the version suffix, so `spec_v1.pdf` and `spec_v2.pdf` share ids. You can override it with `--doc-id`.
- `section` is the section number when there is one (renaming a heading does not change ids), otherwise the heading text.
- The normalized text is NFKC-folded (`ﬁ` → `fi`, no-break space → space), lower-cased with whitespace collapsed, quotes and dashes unified, and trailing punctuation dropped. Re-wrapping a line or switching between PDF, DOCX and TXT does not change the id.
- Re-ordering requirements or editing *other* requirements never changes an id. Editing the requirement itself, or moving it to another section, changes the extractor's id. **Version handling** (below) carries the old id over in those cases.

Because ids are deterministic, detection's finding ids (`F-<requirement_id>-<type>`) and the reviewer's decisions survive re-running a document (`detection/tests/test_extraction_integration.py`).

## Batch ingestion (Week 6)

```bash
python -m specflow_extract.ingest_batch data/samples/ [more folders or files] [--recursive] [--out-dir out/]
```

Every supported file is extracted. A failure (corrupt, encrypted, scanned, truncated) is logged with its exception type and message, and the batch continues. Other extensions are logged as `skipped`. The output goes to `logs/ingestion/<run>.jsonl` and `.csv` (per file: format, pages, requirements, time, warnings, error) and `<run>_summary.json` (successes, failures, average time per page, total requirements). See `reports/ali_week6_7_report.md`.

## Version handling (Week 7)

```bash
python -m specflow_extract.version_diff spec_v1.pdf spec_v2.pdf                        # table: id, change, similarity, old/new text
python -m specflow_extract.version_diff v1.requirements.json spec_v2.pdf \
    --records-out out/spec_v2.requirements.json --ledger out/spec.ids.json --json out/diff.json \
    --db ../detection/output/specflow_findings.db --handoff-out out/handoff.json
```

- Every requirement is classified `unchanged` / `modified` / `added` / `removed`, plus `moved`. Matching is layered: exact, then anchored (same label, or same section and ordinal), then similarity. The thresholds `--match-threshold 0.85`, `--low-threshold 0.60` and `--anchor-threshold 0.70` are configurable.
- Unchanged and modified requirements keep the old id; added ones get an id that was never issued before; removed ids are retired. `--records-out` writes the new version's records with those ids. Use them as OLD next time.
- `--handoff-out` lists the findings and test cases linked to modified or removed requirements, with `needs_review` and `stale_reason`. Approved tests are flagged, never unapproved. The detection DB is opened read-only.
- Design: `docs/version_handling_design.md`. Shapes: `schemas/version_diff.schema.json`, `schemas/version_handoff.schema.json`. Proposed contract additions: `docs/schema_change_proposal_versioning.md`. Spot check: `reports/ali_week6_7_report.md`.

From Python: `from specflow_extract.versioning import diff_versions, flag_affected, MatchConfig, IdLedger`.

## Evaluation

```bash
python scripts/evaluate.py --dataset ../data/eval_set/ --out results/seg_eval.json     # every gold file in a folder
python scripts/evaluate.py --doc ../docs/sample_srs.txt --gold ../docs/gold_set.json    # one document
```

Gold format and metrics: `../docs/segmentation_eval.md`. The headline number is **strict micro F1** (exact span), with lenient F1 (span IoU ≥ 0.5) beside it to separate boundary errors from misses.

`docs/gold_set.json` (12 requirements, 3 non-requirement traps, labelled on `docs/sample_srs.txt`): **12/12 correct, 0 false positives, 0 boundary errors**, with offsets identical to the labels (`tests/test_extraction.py::test_gold_set_exact`). This is one small document, so treat the result as a regression check, not a measure of accuracy.

## Cross-module checks (Week 9)

```bash
python extraction/scripts/check_contract.py      # schema mirror, records, undeclared fields, candidate pairs, detection, API pass-through, UI contract
python extraction/scripts/demo_check.py          # ingest -> detect -> tests -> accept/reject/edit -> persist -> traceability -> highlighting
```

Both run from the repo root in the detection virtualenv, offline (mock LLM). `tests/test_contract_check.py` runs the first in CI.

## Known limits

- Scanned PDFs have no text layer. They are reported as an error (`run OCR first`) and nothing is extracted.
- PDF layout is reconstructed from pypdf's text: multi-column pages, side-by-side tables and footnotes may interleave. A PDF table is only recognised row by row when each row starts with an id (`IF-01 …`). Header/footer removal needs the same line on (almost) every page.
- Version matching is lexical. A heavy rewording (similarity < 0.60, or < 0.70 when only the position anchors it) shows as removed + added rather than modified.
- Legacy `.doc` is rejected; save as `.docx`.
- Splitting is rule-based. One modal followed by a list of verbs (`shall log, alert and record`) stays as one requirement. Detection may flag it, but it is not split.
- `should` is treated as a requirement keyword, as agreed. Detection decides whether it is too weak.
