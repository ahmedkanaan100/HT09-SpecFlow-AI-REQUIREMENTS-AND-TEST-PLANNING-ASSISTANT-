# Source highlighting: what extraction now provides (for Ahmed's UI and Amyn's API)

**From:** Ali Aljasim. **Schema:** `extraction/schemas/requirement.schema.json` v1.1.0, mirrored in `detection/schemas/upstream/`.
These are additive, optional fields. No existing field changed, and detection still needs only `requirement_id` and `text`.

## Per requirement: `highlight`

One entry per page the requirement touches. A sentence that runs across a page break has two entries.

```json
{ "page": 2, "char_start": 176, "char_end": 182, "page_char_start": 0, "page_char_end": 6,
  "boxes": [[72.0, 74.0, 108.1, 84.0]] }
```

- **Text view.** Highlight `document_text[char_start:char_end]`, or `page_char_*` within one page's text. Joining all entries gives `source_text`.
- **Page overlay (PDF).** `boxes` holds one `[x0, top, x1, bottom]` per printed line, in PDF points, origin at the **top-left**. With PDF.js: `scale = canvas.width / pages[i].width`, then draw `x0*scale, top*scale, (x1-x0)*scale, (bottom-top)*scale`. It is `null` for DOCX/TXT and for rotated pages; fall back to the text view there.
- **Offsets are code points.** Use `Array.from(text)` before slicing, as PR #6 already does for evidence.

## Envelope: `pages`, `document_length`, `document_text`

`pages[i] = {page, char_start, char_end, width, height}`. `document_text` is included with `--include-text` or `to_dict(include_text=True)`.

## What is still needed for the page overlay (not in extraction)

The API passes the records through unchanged, so `highlight` already reaches the UI (checked by `extraction/scripts/check_contract.py`, check 6). But the API keeps **neither the uploaded file nor the document text**, so the UI has nothing to render the boxes on. A minimal addition on the API side (Amyn):

- On `POST /api/analyze` with a document, keep the uploaded bytes and `ExtractionResult.to_dict(include_text=True)` minus `requirements`, keyed by `doc_id` + `version`.
- `GET /api/document` returns `{source_doc, doc_id, version, document_text, pages}`, and `GET /api/document/file` returns the original bytes for PDF.js.

I can write this if Amyn prefers. It touches `api.py` and `storage.py`, so it is Amyn's call.

## Verified

- Boxes were rendered over the sample PDFs and checked by eye: compound pieces on one line get separate boxes, run-on sentences are split by page, and headers are excluded.
- `extraction/scripts/demo_check.py`: 16/16 spans exact and 16/16 with boxes through the API, both on this branch and merged with PR #6.
