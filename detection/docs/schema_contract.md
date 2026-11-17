# Schema contract - findings and test cases (v1.0.0)

**Owner:** Amyn Jiwani &nbsp;|&nbsp; **Sign-off needed from:** Ali Aljasim (input shape), Khalid Kanaan (candidate pairs), Ahmed Kanaan (UI consumer) &nbsp;|&nbsp; **Machine-readable source of truth:** `schemas/*.json`

The JSON Schemas are the contract; this page explains them. `tests/test_schemas.py` fails if the code's enums ever differ from the schema files, and the validator re-checks every finding against `schemas/finding.schema.json` before storing it, so the code cannot silently drift from the contract.

## 1. Data flow and who owns what

```
Ali Aljasim extraction output  ->  [Amyn Jiwani detection]  ->  findings (SQLite + JSON)  ->  Ahmed Kanaan UI
Khalid Kanaan candidate pairs    ->  [Amyn Jiwani detection]  ->  test cases (Week 6+)       ->  Ahmed Kanaan UI
```

| Shape | Owner | File |
|---|---|---|
| Requirement record | Ali Aljasim | `schemas/upstream/requirement.schema.json` (mirror - replace with A's file) |
| Candidate pair | Khalid Kanaan | `schemas/upstream/candidate_pair.schema.json` (mirror - replace with B's file) |
| **Finding** | **Amyn Jiwani** | `schemas/finding.schema.json` |
| **Test case** | **Amyn Jiwani** | `schemas/test_case.schema.json` |
| Model-facing tool schemas | Amyn Jiwani | `schemas/tools/report_findings.tool.json`, `schemas/tools/propose_test_cases.tool.json` |
| Reviewer `status` values | Ahmed Kanaan | enum shared by finding and test case |

## 2. Input from Ali Aljasim - requirement record

```json
{
  "requirement_id": "REQ-0042",
  "text": "The dashboard shall load quickly.",
  "source_doc": "spec_v1.pdf",
  "version": "v1",
  "page_section": "3.2",
  "char_start": 1840,
  "char_end": 1873
}
```

Detection **requires only** `requirement_id` and `text`; every other field is passed through untouched. Ali Aljasim's extractor (`extraction/`, schema `schemas/upstream/requirement.schema.json`) also writes `source_text`, `page`, `section`, `section_title`, `modal`, `normalized_text` and `split`. Constraints I rely on:

- `requirement_id` is an opaque, stable string with **no whitespace, quotes, `<`, `>` or `&`** (it is placed inside prompt tags). Records that break this are reported in `rejected_inputs`, not crashed on.
- `char_start`/`char_end` are offsets of `source_text` (the verbatim slice) in the extracted document text. They are **not** modified by detection. `text == source_text` except for a piece of a split compound requirement (`split != null`), whose `text` is the self-contained statement with subject or lead-in restored (a list item such as "door forced open" cannot be checked on its own). So the document-level highlight `char_start + evidence_char_start` is exact only when `split` is null; for split pieces, highlight `source_text` instead.
- Empty text, heading-only text and non-string text are handled before any LLM call (status `skipped_empty`, `skipped_heading`, `invalid_input`).

## 3. Input from Khalid Kanaan - candidate pair

```json
{ "id_a": "REQ-0007", "id_b": "REQ-0031", "similarity": 0.91, "suspected_type": "duplicate" }
```

`suspected_type` is `duplicate`, `conflict` or `unknown`; it is only a hint to the model. Pairs are unordered: `(a,b)` and `(b,a)` count as one pair. Pairs that reference unknown, skipped or identical requirements are skipped and listed in the run output (`skipped_pairs`).

## 4. Output - finding

```json
{
  "finding_id": "F-REQ-0042-missing_measure",
  "requirement_id": "REQ-0042",
  "issue_type": "missing_measure",
  "evidence_quote": "quickly",
  "evidence_char_start": 25,
  "evidence_char_end": 32,
  "confidence": 0.93,
  "explanation": "No load-time limit is given; a single bound such as 'within 3 seconds' would make this verifiable.",
  "related_requirement_id": null,
  "status": "pending",
  "prompt_version": "detect_v1",
  "model": "claude-sonnet-5-5",
  "created_at": "2026-10-06T14:02:11Z"
}
```

| Field | Type | Meaning / rule |
|---|---|---|
| `finding_id` | string | Deterministic. Single: `F-<requirement_id>-<issue_type>`. Pair: `F-<lo_id>-<issue_type>-<hi_id>` (ids sorted). Re-running detection produces the same id, so reviewer decisions and traceability links survive. |
| `requirement_id` | string | Requirement the finding is about. For pair findings, the requirement the quote was taken from. |
| `issue_type` | enum | `ambiguous`, `missing_measure`, `untestable`, `duplicate_meaning`, `potential_conflict`. Closed list. |
| `evidence_quote` | string | **Verbatim** slice of the requirement text. Enforced by the validator. |
| `evidence_char_start` / `evidence_char_end` | integer | Position of the quote **inside the requirement's `text`**, end exclusive, in **Unicode code points** (Python `str` indices). Computed by the validator, never by the model. Document-level offset = `char_start + evidence_char_start` when the requirement's `split` is null (section 2). |
| `confidence` | number 0-1 | Model-reported; nothing below 0.5 is requested. |
| `explanation` | string | One or two sentences. |
| `related_requirement_id` | string or null | The other requirement for `duplicate_meaning` / `potential_conflict`; **null for every other type** (schema-enforced). |
| `status` | enum | `pending`, `accepted`, `not_accepted`, `changed`, `approved`. Detection writes `pending`; **only the reviewer UI changes it**. |
| `prompt_version`, `model`, `created_at` | string | Provenance (optional in the schema; always written by detection). |

`additionalProperties` is **false**: adding a field is a deliberate change (section 8), which is how we avoid format drift in Week 9.

### Rules the UI can rely on

1. One requirement can have several findings, but **at most one per issue type** (per pair for pair types).
2. A pair finding belongs to **both** requirements. Query `requirement_id = X OR related_requirement_id = X` (`FindingStore.get_findings(requirement_id=X)` does this).
3. "No issues found" is a **fact, not an absence**: the `checks` table/array has an entry for that requirement with `status: "checked"` and `findings_count: 0`. A requirement with no entry has not been checked.
4. Re-running detection **never overwrites a reviewer's `status`**. Findings that are no longer produced are removed only if still `pending`.
5. Fields may be empty strings only where the schema allows it; the UI should still tolerate missing optional fields (`prompt_version`, `model`, `created_at`).

## 5. Output - checks (UI state for "checked / skipped / error")

```json
{ "check_key": "REQ-0042", "kind": "requirement", "status": "checked", "findings_count": 1, "rejected_count": 0, "detail": "" }
```

`kind` is `requirement` or `pair` (pair key = `<lo_id>~<hi_id>`). `status` is one of `checked`, `skipped_empty`, `skipped_heading`, `invalid_input`, `error`. `rejected_count > 0` means the model reported findings that the validator threw out (e.g. a fabricated quote); the UI may show a small "model claim rejected" hint but must not show the rejected content as a finding.

## 6. Output - test case (finalised now, generated from Week 6)

```json
{
  "test_case_id": "TC-REQ-0042-1",
  "requirement_id": "REQ-0042",
  "finding_id": "F-REQ-0042-missing_measure",
  "title": "Dashboard initial load time",
  "preconditions": ["Dashboard server running with the reference dataset"],
  "steps": ["Open the dashboard URL in a cold browser session", "Record the time until the alarm-status panel is rendered"],
  "expected_result": "The panel renders within 3 s in at least 95 of 100 loads.",
  "status": "pending"
}
```

`finding_id` is null when the test verifies the requirement directly. `steps` has at least one entry; `preconditions` may be empty. A test case must reference an existing `requirement_id`; the traceability matrix (Ahmed Kanaan) links requirement -> finding -> test case through these three ids.

**Generation rules (Week 6, `specflow_detect/testgen.py`):** every finding that is not `not_accepted` gets exactly one test (pair findings: on the requirement the evidence was quoted from); a requirement with no findings gets one direct test. `test_case_id` is `TC-<requirement_id>-<n>`, allocated once per (requirement, finding) and stable across re-runs. Reviewed tests (status != `pending`) are never overwritten. A test is stored only if it passes the "valid test" rules in `docs/test_validity.md`. Per-requirement outcome is stored in `testgen_checks` (`generated`, `partial`, `error`, `skipped_reviewed`).

## 7. Reading findings from the UI

Source of truth is a SQLite file (default `output/specflow_findings.db`, tables `findings` and `checks`, WAL mode so reads work while detection runs). `output/findings.json` is a flat export with the same content:

```json
{ "schema_version": "1.0.0", "exported_at": "...", "findings": [ ... ], "checks": [ ... ] }
```

> **Offsets are code points.** JavaScript strings are UTF-16, so text containing emoji or other astral characters will mis-highlight if you slice with `String.prototype.slice`. Use code-point slicing:
>
> ```js
> const cps = Array.from(requirementText);
> const quote = cps.slice(f.evidence_char_start, f.evidence_char_end).join("");  // === f.evidence_quote
> const docStart = req.char_start + f.evidence_char_start;                        // document-level highlight start
> ```
>
> A cheap safety net: if `quote !== f.evidence_quote`, fall back to highlighting by searching for `f.evidence_quote` in the text.

### Reviewer edits

- Editing a finding's `explanation` from the UI sets `status: "changed"`, and later detection runs keep the reviewer's text.
- Editing a test case's `title`, `preconditions`, `steps` or `expected_result` is checked against `test_case.schema.json` and sets `status: "changed"`.
- The UI labels `not_accepted` as "Rejected". The stored value is always the contract enum.

### REST API (Week 6)

Ahmed Kanaan's UI reads all of the above through `specflow_detect/api.py` (`GET /api/workspace`, `PATCH /api/findings/{id}`, `PATCH /api/test-cases/{id}`, `POST /api/analyze`). See `docs/api.md`. The API serves the contract shapes unchanged. `output/test_cases.json` is the flat-file export for test cases (`{schema_version, exported_at, test_cases, testgen_checks}`).

### Document revisions (Week 7)

When a revised document is analysed with the same requirement IDs (Student A's stable IDs, or a `change_type` field per record), `specflow_detect/versioning.py` classifies each requirement as `unchanged`, `modified`, `added` or `removed`.

- Only `added` and `modified` requirements, and candidate pairs touching them, are re-run.
- Finding and test-case shapes do **not** change, and no new statuses are added. Instead, `trace_flags` (store table and API) lists reviewed items whose requirement changed after the decision. The `requirement_changes` table holds the per-requirement change type for the latest revision.

## 8. Changing the contract

1. Open a PR that changes `schemas/*.json`, this file and (if needed) `specflow_detect/constants.py`.
2. Bump `SCHEMA_VERSION` (`constants.py`) and the version in this file's title: patch = clarification, minor = additive optional field, major = anything that can break a reader.
3. Run `pytest`; `tests/test_schemas.py` must pass. Ahmed Kanaan confirms the UI still reads the new shape.
4. Freeze in Week 11; after that, only fixes.


