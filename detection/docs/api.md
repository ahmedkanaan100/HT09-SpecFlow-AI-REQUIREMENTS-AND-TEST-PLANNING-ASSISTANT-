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
| GET | `/api/versions` | | archived workspace snapshots, newest first; each includes `version_id`, `archived_at`, requirements, findings, tests and checks |
| GET | `/api/requirements` | | Ali Aljasim records used for the last run |
| GET | `/api/findings?requirement_id=&status=` | | findings; `requirement_id` also matches pair findings via `related_requirement_id` |
| GET | `/api/test-cases?requirement_id=&finding_id=` | | test cases |
| GET | `/api/checks` | | `{checks, testgen_checks}` |
| PATCH | `/api/findings/{finding_id}` | `{status?, explanation?}` | updated finding. Editing the explanation without a status sets `changed`. |
| PATCH | `/api/test-cases/{test_case_id}` | `{status?, title?, preconditions?, steps?, expected_result?}` | updated test case. Edits are schema-checked and set `changed`. |
| POST | `/api/analyze` | multipart `file` (+ optional `pairs_file`) | `{summary, workspace, input_note}` |
| POST | `/api/analyze/json` | `{requirements, candidate_pairs?, label?, generate_tests?}` | same; for Ali Aljasim/B modules to push output directly |
| POST | `/api/analyze/sample` | | runs the Week 3 set + stub pairs |
| POST | `/api/test-cases/regenerate` | | re-runs test generation from current findings (rejected findings lose their tests; reviewed tests kept) |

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
  "runs": { "detection": { "run_id": "...", "model": "...", "is_mock": false, "prompt_version": "detect_v1", "stats": { } }, "testgen": { } }
}
```

### Errors the UI should expect

`404` unknown id · `409` an analysis is already running · `415` unsupported file type · `422` invalid input (bad status, empty explanation, schema-invalid test edit, no requirements found, unreadable document) · `503` the LLM client is unavailable (for example, no API key). Each error body is `{ "detail": "<human-readable message>" }`.
