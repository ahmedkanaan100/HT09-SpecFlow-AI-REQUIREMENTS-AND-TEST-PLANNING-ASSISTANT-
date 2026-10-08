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
  "schema_version": "1.0.0", "extractor_version": "extract_v1",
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
| `char_start` / `char_end` | Unicode code points into the **document text**. For `.txt`/`.md` that is the decoded file itself. For `.docx`, it is one line per paragraph or table cell. For `.pdf`, it is one line per paragraph, with headers/footers removed and wrapped lines joined. `--text-out` writes this text. |
| `page` | PDF: always. DOCX: only when Word saved page-break markers (otherwise `null`). TXT: only with form feeds. |
| `section`, `section_title` | From numbered headings (`3.2 Logging`, `Section 4: …`), Word heading styles (auto-numbering reconstructed), or short title lines. |
| `version` | Precedence: `--version`, then a `Version: 1.0` line near the top of the document, then the file name (`spec_v2.pdf` → `v2`), then `v1`. |

## Requirement detection

- A sentence is a requirement if it uses **shall**, **must** or **should** as a verb (case-insensitive). `will`/`may` are not requirement keywords.
- Excluded: notes/examples/rationale (`Note: …`), and modal verbs that are *mentioned* rather than used (`"shall" denotes a mandatory requirement`, `use shall for mandatory behaviour`, a heading such as `4 Shall Statements Summary`).
- Sentences are split on `.!?`, but not after abbreviations (`e.g.`, `i.e.`, `Fig.`…) or inside numbers (`TLS 1.2`). Wrapped lines are joined: in PDFs by line width, and in text files when the next line starts in lower case.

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
- The normalized text is lower-cased with whitespace collapsed, quotes and dashes unified, and trailing punctuation dropped. Re-wrapping a line or switching between PDF, DOCX and TXT does not change the id.
- Re-ordering requirements or editing *other* requirements never changes an id. Editing the requirement itself, or moving it to another section, does. Matching those across versions is the Week 7 version-diff work.

Because ids are deterministic, detection's finding ids (`F-<requirement_id>-<type>`) and the reviewer's decisions survive re-running a document (`detection/tests/test_extraction_integration.py`).

## Evaluation

`docs/gold_set.json` (12 requirements, 3 non-requirement traps, labelled on `docs/sample_srs.txt`): **12/12 correct, 0 false positives, 0 boundary errors**, with offsets identical to the labels (`tests/test_extraction.py::test_gold_set_exact`). This is one small document, so treat the result as a regression check, not a measure of accuracy.

## Known limits

- Scanned PDFs have no text layer. They are reported as an error (`run OCR first`) and nothing is extracted.
- PDF layout is reconstructed from pypdf's text: multi-column pages, side-by-side tables and footnotes may interleave. Header/footer removal needs the same line on (almost) every page.
- Legacy `.doc` is rejected; save as `.docx`.
- Splitting is rule-based. One modal followed by a list of verbs (`shall log, alert and record`) stays as one requirement. Detection may flag it, but it is not split.
- `should` is treated as a requirement keyword, as agreed. Detection decides whether it is too weak.
