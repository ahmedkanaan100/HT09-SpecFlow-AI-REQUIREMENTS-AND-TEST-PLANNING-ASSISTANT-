# Detection API - how Ahmed Kanaan's UI reads Amyn Jiwani's output

**Owner:** Amyn Jiwani &nbsp;|&nbsp; **Consumer:** Ahmed Kanaan (`frontend/`) &nbsp;|&nbsp; **Code:** `specflow_detect/api.py` &nbsp;|&nbsp; **Tests:** `tests/test_api.py`

The API serves exactly the contract shapes in `docs/schema_contract.md` from the same SQLite store the CLI writes. It adds no new finding or test-case fields. Reviewer decisions sent with PATCH are written to that store, so they survive page reloads and re-runs.

## Run it

```bash
cd detection
pip install -r requirements.txt
python scripts/serve_api.py --client mock         # offline, no API key (keyword mock + template tests)
python scripts/serve_api.py --client anthropic    # real LLM; needs ANTHROPIC_API_KEY
```

Then, in `frontend/`, run `npm run dev` and open http://localhost:3000. The UI uses `NEXT_PUBLIC_SPECFLOW_API_URL` (default `http://localhost:8000`). If the API is not running, the UI falls back to Ahmed Kanaan's mock data and says so in the header.

| Variable | Default | Meaning |
|---|---|---|
| `SPECFLOW_CLIENT` | `anthropic` if `ANTHROPIC_API_KEY` is set, else `mock` | which LLM client runs analyses |
| `SPECFLOW_MODEL` | `constants.DEFAULT_MODEL` | model id for `anthropic` |
| `SPECFLOW_DB` | `output/specflow_findings.db` | SQLite store (same file as the CLI) |
| `SPECFLOW_CALL_LOG` | `results/call_log.jsonl` | per-call log (input, output, latency, tokens) |
| `SPECFLOW_OUTPUT_DIR` | `output/` | `findings.json` and `test_cases.json` are re-exported after every change |
| `SPECFLOW_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | allowed browser origins |

## Endpoints

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/health` | | `{status, schema_version, client, is_mock, requirements_loaded}` |
| GET | `/api/workspace` | | everything the UI needs in one call (below) |
| GET | `/api/document?include_text=` | | the document behind the current requirements, for source highlighting: `document_text`, `pages` (each page's text slice and `width`/`height` in PDF points), `file_url`, `matches_workspace` (below) |
| GET | `/api/document/file` | | the original upload, byte for byte (`application/pdf`, DOCX, TXT or MD), served inline; `404` for JSON and sample inputs |
| GET | `/api/versions` | | archived workspace snapshots, newest first; each includes `version_id`, `archived_at`, requirements, findings, tests and checks |
| GET | `/api/requirements` | | Ali Aljasim records used for the last run |
| GET | `/api/findings?requirement_id=&status=` | | findings; `requirement_id` also matches pair findings via `related_requirement_id` |
| GET | `/api/test-cases?requirement_id=&finding_id=` | | test cases |
| GET | `/api/checks` | | `{checks, testgen_checks}` |
| PATCH | `/api/findings/{finding_id}` | `{status?, explanation?}` | updated finding. Editing the explanation without a status sets `changed`. |
| PATCH | `/api/test-cases/{test_case_id}` | `{status?, title?, preconditions?, steps?, expected_result?}` | updated test case. Edits are schema-checked and set `changed`. |
| POST | `/api/analyze` | multipart `file` (+ optional `pairs_file`, `as_revision`) | `{mode, summary, workspace, input_note}`; `mode` is `full` or `revision` |
| POST | `/api/analyze/json` | `{requirements, candidate_pairs?, label?, generate_tests?, as_revision?}` | same; for Ali Aljasim/B modules to push output directly |
| POST | `/api/analyze/sample` | | runs the Week 3 set + stub pairs |
| GET | `/api/demo` | | Week 12 guided demo: `{available, filename, bytes, default_mode, live_available, note}` for the pre-loaded document (`extraction/samples/door_controller_spec_v1.pdf`, override with `SPECFLOW_DEMO_DOC`) |
| POST | `/api/analyze/demo` | `{mode: "auto" \| "mock"}` (optional) | runs the pre-loaded document through the same path as an upload, so the PDF is stored for highlighting; `mock` forces the offline client even on a live server and is recorded as mock. Label `demo:<file>` in Live Runs |
| POST | `/api/test-cases/regenerate` | | re-runs test generation from current findings (rejected findings lose their tests; reviewed tests kept) |
| GET | `/api/runs?limit=` | | Week 12. `{active, history, stages}`: the analysis running now (stages finished so far) and past analyses, newest first, each with per-stage timings and owners |
| GET | `/api/runs/{history_id}` | | one run record |
| POST | `/api/runs/{history_id}/client-timing` | `{round_trip_ms, render_ms}` | the UI reports what the reviewer waited for; fills the `frontend` stage and `end_to_end_s` |
| GET | `/api/assistant` | | assistant status: `mode` (`model` or `offline`), `ready`, `detail`, and the guide in use |
| POST | `/api/assistant/ask` | `{question, mode?: "auto" \| "offline"}` | `{answer, mode, sources, tools_used, read_only, note?, run?}`; read-only; answers offline when the model is off or fails |
| GET | `/api/assistant/guide?include_text=` | | the guide the assistant answers "how do I" questions from |
| POST | `/api/assistant/guide` | multipart `file` (.md, .markdown, .txt) | replaces the built-in guide; kept across documents |
| DELETE | `/api/assistant/guide` | | back to the built-in guide |

Every `/api/analyze*` response also carries `history_id`, the run record for that analysis (see `docs/e2e_and_assistant.md`).

`status` values are the contract enum: `pending`, `accepted`, `not_accepted`, `changed`, `approved`. The UI shows `not_accepted` as "Rejected" (mapping in `frontend/src/lib/specflowAdapter.ts`).

### Upload formats (`/api/analyze`)

| File | Handled by |
|---|---|
| `.json` array of requirement records | Ali Aljasim's extraction output, used as is |
| `.json` object `{requirements, candidate_pairs}` | Ali Aljasim + Khalid Kanaan outputs together |
| `.pdf`, `.docx`, `.txt`, `.md` | Ali Aljasim's extraction module (`extraction/specflow_extract`), plus Khalid Kanaan's automatic candidate detection. Unreadable files (corrupt, password-protected, scanned PDF without text) return `422`. |
| `.doc`, other | `415` with a message (save legacy `.doc` as `.docx`). |

Across revisions, reviews are retained only for the same requirement ID, document identity and exact analysed text. The extractor supplies optional `doc_id`; older records fall back to the source filename with its version suffix removed. Changed or removed requirements and pair findings involving them are removed from the current workspace along with dependent tests, even if reviewed. Before replacing a changed requirement snapshot, the previous requirements, findings, tests and checks are archived in SQLite and available through `GET /api/versions`. The archive is separate from current UI results; there is no history browser or restore operation yet. Re-uploading identical records does not create another archive.

Edited extractor text normally receives a new ID. No fuzzy predecessor mapping or automatic approval transfer is attempted. JSON inputs that reuse an ID with different text also require fresh review. Unknown or missing source metadata cannot establish document identity beyond the provided fields.

Omitting `candidate_pairs` (or passing null) uses automatic detection; an explicit empty list disables pair detection. This applies to JSON uploads and the pipeline CLI as well. Existing finding/test contracts remain unchanged.

**Incremental revision mode (Week 7, opt-in).** Send `as_revision=true` (form field on `/api/analyze`, JSON field on `/api/analyze/json`, `--revision` on the CLI) to apply a revised document differently from the default above:

- The current workspace is archived in `versions` first, exactly as in the default path.
- Requirements are compared by ID: unchanged, modified, added or removed. A `change_type` field on the records is used when present.
- Only added and modified requirements, and candidate pairs touching them, go to the LLM. Automatic candidate detection still runs when no pairs are supplied.
- Unchanged requirements keep their findings, tests and decisions without being re-analysed.
- Pending items of removed requirements are deleted. Reviewed findings and tests whose requirement changed or was removed are **kept and flagged** in `trace_flags` (reason per item) instead of being removed, so the reviewer can decide. Their status is never changed automatically, and any reviewer action clears the flag.
- Because the extractor usually gives edited text a new ID, an edited requirement normally appears as one removed plus one added requirement. The removed one's reviewed items are flagged `requirement_removed`.

A later default (non-revision) run reconciles as described above and clears `requirement_changes` and `trace_flags`.

### `GET /api/workspace`

```json
{
  "schema_version": "1.0.0",
  "requirements": [ { "requirement_id": "T08", "text": "...", "source_doc": "...", "version": "v1", "page_section": "n/a", "char_start": 0, "char_end": 0 } ],
  "findings":     [ /* finding contract objects */ ],
  "checks":       [ /* {check_key, kind, status, findings_count, rejected_count, detail} */ ],
  "test_cases":   [ /* test-case contract objects */ ],
  "testgen_checks": [ { "requirement_id": "T08", "status": "generated", "tests_count": 1, "rejected_count": 0, "detail": "" } ],
  "requirement_status": { "T08": { "detection": { /* check */ }, "testgen": { /* testgen check */ } } },
  "runs": { "detection": { "run_id": "...", "model": "...", "is_mock": false, "prompt_version": "detect_v1", "stats": { } }, "testgen": { } },
  "version_changes": [ { "requirement_id": "REQ-001", "change_type": "modified", "from_version": "v1", "to_version": "v2", "old_text": "...", "new_text": "..." } ],
  "trace_flags": [ { "item_type": "finding", "item_id": "F-REQ-001-missing_measure", "requirement_id": "REQ-001", "reason": "evidence_no_longer_in_text", "detail": "status was 'accepted'" } ]
}
```

`requirement_status[<id>].version` is `unchanged`, `modified`, `added` or null (no revision yet). The `trace_flags` reasons are `requirement_removed`, `related_requirement_removed`, `evidence_no_longer_in_text`, `not_reproduced_after_change` and `requirement_modified`.

### Source document and PDF highlighting (`GET /api/document`, `GET /api/document/file`)

Added after the Week 12 frontend test, which found that the API returned each requirement's `highlight` boxes but not the document they belong to. Every `/api/analyze` response now carries `document` (the fields below, without the text). Each upload of a `.pdf`, `.docx`, `.txt` or `.md` stores its extracted text, its page sizes and the original file next to the requirements. A revision upload replaces them. A JSON bundle produced with `--include-text` stores the text and pages but has no file. JSON arrays and the sample set clear them.

```json
{ "available": true, "matches_workspace": true, "has_text": true, "has_file": true,
  "filename": "door_controller_spec_v1.pdf", "media_type": "application/pdf", "doc_id": "door_controller_spec", "version": "v1",
  "document_length": 1308, "file_sha256": "c74b...",
  "pages": [ { "page": 1, "char_start": 0, "char_end": 750, "width": 612.0, "height": 842.0 } ],
  "text_url": "/api/document", "file_url": "/api/document/file", "document_text": "..." }
```

To draw a requirement on the PDF, render page `h.page` with PDF.js from `file_url`. Then, for each `h` in `requirement.highlight`, draw each box in `h.boxes`. A box is `[x0, top, x1, bottom]` in PDF points, with the origin at the page's top-left, so multiply it by `renderedWidth / pages[h.page - 1].width`. For text highlighting, `document_text.slice(h.char_start, h.char_end)` returns the requirement text (code-point offsets). Joining all of a requirement's slices gives back `source_text`. Draw nothing when `matches_workspace` is false. `fetchSourceDocument()` and `sourceDocumentFileUrl()` in `frontend/src/lib/specflowApi.ts` wrap both calls. The UI does all of this in "View on PDF" (`frontend/src/components/PdfSourceView.tsx`, using PDF.js, with the decision logic in `frontend/src/lib/pdfHighlight.ts`). The panel sits under each requirement, finding and traceability row whose source is a PDF. During an analysis, both endpoints return `409`, like `/api/workspace`.

### Errors the UI should expect

`404` unknown id · `409` an analysis is already running · `415` unsupported file type · `422` invalid input (bad status, empty explanation, schema-invalid test edit, no requirements found, unreadable document) · `503` the LLM client is unavailable (for example, no API key). Each error body is `{ "detail": "<human-readable message>" }`.
