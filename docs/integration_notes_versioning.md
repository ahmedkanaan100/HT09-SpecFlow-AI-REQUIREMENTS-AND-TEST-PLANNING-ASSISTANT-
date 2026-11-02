# Integration notes: Week 6–7 extraction and version handling

From Ali Aljasim. No code in `detection/` or `frontend/` was changed. Every hook below is a suggestion for its owner.

## Conflict to resolve first: revision handling in `FindingStore` (PR #3)

PR #3 (`detection/specflow_detect/storage.py`, `_reconcile_requirements`) handles a re-upload like this: for every requirement whose id or exact text changed, it **deletes the current findings and tests, including approved and reviewed ones**, after archiving them in the `versions` table. It also deliberately does no predecessor matching ("Edited extractor text normally receives a new ID"). That conflicts with the agreed Week 7 behaviour:

| | PR #3 today | Week 7 version handling (this branch) |
|---|---|---|
| Reworded requirement | New id; old findings and tests deleted from the workspace (archived) | **Keeps the old id**; findings and tests stay, flagged `needs_review` |
| Approved test on a changed requirement | Deleted from the current workspace | **Flagged, never deleted or unapproved**; the reviewer decides |
| Removed requirement | Findings and tests deleted (archived) | Flagged `requirement_removed`; deletion is a reviewer action |

Suggested change (Amyn and Ahmed, in `storage.py` and `api.py`):

1. Before `run_full_pipeline`, the API extracts the new upload and runs `versioning.diff_versions(store.get_requirements(), new_records)`. It then passes `diff.records` (ids carried over) to the pipeline instead of the raw extraction.
2. In `_reconcile_requirements`, keep the archive snapshot, but replace the deletes with flags. Take the requirement ids from `flag_affected(diff, store.get_findings(), store.get_test_cases())` and set `needs_review`/`stale_reason`/`stale_since_version`. This needs the optional fields in `docs/schema_change_proposal_versioning.md`, or a side table `stale_flags(item_id, kind, reason, version)` until then.
3. Keep `text`-equality as a guard only for JSON uploads that reuse ids without going through the diff.

Until this is agreed, `version_diff` works standalone. It reads the DB **read-only** (`--db`) and writes the handoff JSON. Nothing in the workspace changes.

## Ahmed Kanaan: traceability/UI

- Input: `version_diff ... --db detection/output/specflow_findings.db --handoff-out out/handoff.json`. The shape is `extraction/schemas/version_handoff.schema.json`. Per changed requirement it gives `finding_ids`, `test_case_ids` and `approved_test_case_ids`, plus flat `findings`/`test_cases` lists with `needs_review`, `stale_reason`, `triggered_by_version` and the unchanged `status`.
- `low_confidence_match: true` means the old-to-new pairing itself is uncertain (similarity 0.60–0.85). Show old and new text side by side.
- `id_map` (extracted id to kept id) and `retired_ids` tell you which ids survive. Retired ids never come back, because the `IdLedger` prevents reuse.
- New optional record fields: `page_end` (the highlight may span pages) and `label` (the document's own id, worth showing next to `REQ-…`).

## Amyn Jiwani: detection

- The record shape is unchanged for detection: `requirement_id` and `text` are still all you need. `text == source_text` still holds unless `split` is set.
- Numbered-clause and row-label prefixes (`3.1.2`, `SR-01`) are no longer part of `text`; they are in `label`. Ids of such requirements change once.
- Running headers and footers are now removed from paginated `.txt` files too. For those files, offsets point into the cleaned text (`--text-out`), and `ExtractionResult.raw_span()` maps them back to the file. Plain `.txt` files are unchanged: offsets still point into the file itself.
- Captions (`Figure 3: … shall …`) are never requirements, so detection will not see them.

## Khalid Kanaan: candidate detection

- `version_diff --similarity khalid` uses `specflow_detect.candidate_detection.similarity_score` if it is importable, with no hard dependency. If you add an embedding similarity, any `(a, b) -> float` can be passed as `MatchConfig(similarity=...)`.
- For candidate pairs, prefer `normalized_text` over `source_text`: line-break hyphenation is undone there (`require-\nment` becomes `requirement`).
