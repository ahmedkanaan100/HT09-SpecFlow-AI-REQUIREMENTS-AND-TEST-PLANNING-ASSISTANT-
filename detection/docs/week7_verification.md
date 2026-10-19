# SpecFlow Week 7 verification

Inspected local `main` at `5a2963d` after extraction and detection merges. The working tree was clean before this work. Changes are uncommitted; nothing was pushed or merged.

## Changes

- Preserve reviewer decisions and edited explanations for unchanged requirement IDs with matching document identity and exact analysed text across revised filenames and reordered requirements.
- Archive the previous requirements, findings, reviewer decisions, tests and checks when the requirement snapshot changes. Read history using `GET /api/versions`.
- Remove current findings/tests for changed or removed requirements, including pair findings where either member changed. This also works when JSON reuses IDs and when test generation is disabled.
- Carry the extractor's document identity (`doc_id`) on each requirement. Ignore standalone document/version metadata headings when deriving section-based IDs.
- Use Khalid's automatic candidate detection in the API and pipeline CLI when pairs are omitted. Explicit `[]` still disables pair detection.
- Show the source/version in the existing review and traceability views, and include version/source metadata in traceability JSON. No UI redesign.
- Add revised sample documents and regression tests. Update API documentation and the committed extraction sample.

## Verification performed

- `cd detection && .venv/bin/python -m pytest -q tests ../extraction/tests`: **204 passed**.
- `cd frontend && npm run build`: **passed**, including TypeScript.
- `cd frontend && npm run lint`: **passed**.
- Run the pipeline CLI on `detection/samples/week7_spec_v1.txt` then `week7_spec_v2.txt`, using one isolated database and `--client mock`: **passed**. v1 checked 3 requirements; v2 checked 4 requirements and 1 candidate pair. Current test links were valid and one prior snapshot was archived.
- Regression cases cover same/different upload filenames, reordered/added/edited requirements, retained reviewer edits and approved tests, archive persistence across API requests, repeated uploads, changed JSON text under a reused ID, pair dependency invalidation, disabled test generation, regeneration and automatic pair selection.
- Existing PDF/DOCX extraction and API upload tests also pass.

The existing detection virtual environment lacked the newly merged extraction package and its PDF/Word dependencies. Installed the repository's declared requirements there. Test/CLI runs used temporary or isolated databases, not the application's existing review database.

## Boundaries and remaining demonstration

All pipeline verification used the offline mock client, with no paid model calls. This establishes integration and traceability behavior, not model detection quality. An interactive browser walkthrough was not performed.

Edited requirements normally receive new extractor IDs and require fresh review. The implementation does not infer semantic predecessor links or transfer approvals to edited text. Older decisions remain in the archive. History is available through the API; there is no history browser or restore UI.

The frontend retains its existing finding-oriented traceability layout. This change does not expand that layout into a complete standalone-test/history browser.

Next.js still emits the pre-existing warning about an unrelated home-directory package-lock file. The build succeeds.

## Suggested manual demonstration

1. Start the backend with the mock client and start the frontend.
2. Upload `detection/samples/week7_spec_v1.txt`. Edit a finding for “respond quickly” and approve its test.
3. Upload `detection/samples/week7_spec_v2.txt`. Confirm that the unchanged requirement retains its review and the display requirement receives new analysis.
4. Open traceability and export JSON; verify v2 source/version details. Inspect `GET /api/versions` for the v1 snapshot.
