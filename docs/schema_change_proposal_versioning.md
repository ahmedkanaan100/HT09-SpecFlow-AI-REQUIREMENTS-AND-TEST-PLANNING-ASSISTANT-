# Schema change proposal: versioning fields (contract v1.0.0 -> v1.1.0)

**Proposed by:** Ali Aljasim (extraction) | **Needs sign-off from:** Amyn Jiwani (contract owner; finding and test-case schemas), Ahmed Kanaan (UI/traceability consumer), Khalid Kanaan (FYI) | **Status:** proposal. **No shared schema file has been edited.**

All changes are **additive and optional**, so per `detection/docs/schema_contract.md` §8 this is a *minor* bump. Nothing below breaks a current reader.

## 1. Requirement record (`extraction/schemas/requirement.schema.json` + mirror in `detection/schemas/upstream/`)

The extractor already writes these fields. The schema has no `additionalProperties: false`, so current records still validate. The proposal is to document them:

| Field | Type | Meaning |
|---|---|---|
| `page_end` | integer or null | Last page of the requirement. Differs from `page` when a sentence runs on across a page break. Null when the format has no pages. |
| `label` | string or null | The document's own label for the requirement: an id-column value or prefix (`IF-02`, `SR-01`) or a numbered clause (`3.1.2 a)`). Not part of `text` and not hashed into the id. |

`doc_id` was added to both requirement schema files by PR #3 (Week 7 integration), so it is already in the contract.

Envelope additions (extraction output only; detection ignores them): `warnings` (list of strings), and `stats.pages`, `stats.captions_skipped`.

## 2. Finding and test case (`detection/schemas/finding.schema.json`, `test_case.schema.json`)

Both schemas set `additionalProperties: false`, so version flags **cannot** be added to a stored finding or test today. Proposed optional fields, identical on both:

```json
"needs_review":        { "type": "boolean", "default": false,
                         "description": "Set when the linked requirement was modified or removed in a newer document version." },
"stale_reason":        { "enum": ["requirement_modified", "requirement_removed", null] },
"stale_since_version": { "type": ["string", "null"], "description": "Document version that triggered the flag." }
```

Rules:
1. Only the version-handling step sets these. `status` is **never** changed by it: an `approved` test stays `approved` and gets `needs_review: true`.
2. The reviewer clears `needs_review` with an explicit action (re-approve, edit, reject).
3. A re-run of detection keeps the flag, the same way it keeps reviewer status today.

Until this is accepted, the flags live **outside** the records, in the handoff file described next. `versioning.annotate()` adds these exact fields to in-memory copies, for the UI's use only.

## 3. New shapes owned by extraction (no contract change)

| File | Shape | Produced by |
|---|---|---|
| `extraction/schemas/version_diff.schema.json` | one change record per requirement (unchanged/modified/added/removed, similarity, old/new location) | `version_diff --json` |
| `extraction/schemas/version_handoff.schema.json` | flagged finding and test ids per changed requirement | `version_diff --handoff-out`, `flag_affected()` |

Both are validated in `extraction/tests/test_versioning.py`.

## 4. If accepted

1. Amyn: add the three optional fields to `finding.schema.json` and `test_case.schema.json` and the SQLite columns (`ALTER TABLE ... ADD COLUMN`, default 0/NULL). Bump `SCHEMA_VERSION` to 1.1.0 and update `schema_contract.md`.
2. Ali: add `page_end` and `label` to both requirement schema files.
3. Ahmed: show a "needs review: requirement changed in v2" badge, plus the old and new text from the handoff.
