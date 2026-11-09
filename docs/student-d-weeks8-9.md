# Student D — Ahmad Kanaan: MCR III progress and challenges

**Project:** HT09 SpecFlow — AI Requirements and Test-Planning Assistant, Toronto Metropolitan University  
**Reporting date:** November 4, 2026  
**Prepared for:** Amyn Jiwani, Student C / project manager  
**Branch:** `ahmad-weeks8-9-reviewer-traceability` (uncommitted local work based on `f5bb9a7`)

## Week 8 accomplishments

Completed requirement-centred traceability across every extracted requirement, all linked findings, all generated/reviewed tests, and both sides of duplicate/conflict pairs. Requirements without findings now retain their direct tests in the matrix and report. The reviewer interface displays multiple findings and tests without truncating results to the first test.

Connected test approval, rejection, reset and structured editing to the existing backend storage endpoint. Finding Accept/Reject/Edit and test editing/approval were verified after browser refresh. Fixed an integration defect in which accepting or rejecting an edited finding allowed a later analysis to replace its reviewer explanation. An additive SQLite migration now tracks reviewer edits independently from review status.

Integrated extracted source fragments with document name, version, page/section and Unicode character offsets. Evidence highlighting uses requirement-relative offsets and exact quote matching. Extracted source spans are shown separately from reconstructed split requirements so restored text is not presented as verbatim source.

## Week 9 accomplishments

Demonstrated the complete application workflow: upload → extraction → automatic candidate selection → mock issue analysis → test generation → reviewer decisions → traceability → report download. The representative v1 document produced **4 requirements, 3 findings and 5 tests**; one requirement had two findings and two tests, and two clean requirements had direct tests.

Generated an initial traceability report and a revised-document report through the actual browser download. Both retain the agreed requirement/finding/test JSON objects, source/version information, review decisions, run provenance and complete link lists. Rejected tests and tests of rejected findings remain visible for audit but are excluded from eligible coverage. These are test plans; eligible coverage does not mean the tests were executed against a product.

Verified revised-document handling: stable unchanged requirements retain review decisions and approved tests; changed or section-moved requirements receive new extractor IDs; obsolete current links are removed and prior snapshots remain archived. Tested regeneration, invalid uploads, service outages, connected empty state and loading feedback. Invalid uploads preserve the previous successful workspace; unsuccessful review saves are not shown as saved.

## Challenges and resolutions

- The previous frontend adapter selected one test per finding, and the matrix/export started from findings instead of requirements. Replaced these joins with complete requirement/finding/test mappings, including direct tests and pair relations.
- Review status had doubled as the signal that an explanation was edited. Stored an independent internal edit flag and added regression tests across later review decisions and reruns.
- Extraction and detection offsets refer to different text scopes, and split requirements may restore a lead-in. Kept evidence highlighting and extracted-source highlighting separate; verified Unicode handling and exact span grounding.
- Empty connected workspaces previously displayed demo records as connected data. Connected empty state now shows zero records; offline demo is explicitly read only and cannot export a saved-results report.
- Generated Playwright reports initially entered lint scanning. Added generated-artifact exclusions and reran lint successfully.
- macOS sandbox restrictions prevented the standalone Chromium browser-test runner from launching. Six frontend mapping/highlighting tests passed; the five browser cases were blocked before UI execution. Completed their main workflow counterparts through the connected browser, with genuine screenshots and a downloaded report.

## Verification results

| Check | Result |
|---|---|
| Extraction + detection/backend tests | **217 passed in 2.02 s** |
| Frontend mapping, report and highlighting tests | **6 passed in 412 ms** |
| Frontend production build | **Passed, exit 0**, including TypeScript and prerendering, after retrying the framework advisory stop |
| Frontend lint | **Passed, exit 0**, no errors or warnings |
| Standalone automated browser runner | **5 browser tests blocked by macOS Chromium launch restrictions**; not counted as passing |
| Connected-browser workflow | Upload, source/evidence, Accept/Reject/Edit, test edit/approval, refresh, rerun, matrix, export, revision, regeneration and error/offline checks passed |
| Downloaded report validation | Both initial and revised reports passed shared schemas, evidence grounding and exact link checks |
| Git whitespace check | Passed |

All analysis and generated-test evidence in this package used the **offline mock client**, not a live LLM. No live-model credentials were available in the process environment or local runtime configuration inspected. Browser/API tests used an isolated database, preserving existing application review data.

## Limitations and team follow-up

- **Live-model validation remains outstanding.** Student C should validate detection/test proposal quality with approved credentials and the team evaluation set; these mock results are integration evidence only. The mock can flag a high-similarity pair as a duplicate even where a human would disagree.
- Source highlighting covers **extracted text fragments** and their page/character metadata. It is not an overlay on the original PDF/Word page. A page-image overlay needs Student A's rendered-page coordinates/assets. Original extraction offsets and text remain available in the report.
- The current generator proposes one test per finding, or one direct test without findings. The frontend now retains and displays all tests supplied; multiple tests per finding are covered by mapping tests, not generated by the current mock workflow.
- History remains an API/SQLite archive; a history restore UI is outside these milestones.
- The export now uses a versioned report envelope instead of the former flat findings array. Consumers must read `requirements`, `findings`, `test_cases` and `traceability` from that envelope. Shared inner JSON shapes are unchanged.
- Next.js reports a **security-upgrade advisory** for the installed framework version. The build succeeds after its reminder, but the advisory remains a deployment follow-up. The unrelated home-directory lockfile warning also remains.
- A fresh GitHub fetch failed because command-line authentication was unavailable; the connected repository lookup was also unavailable. Work starts from the latest locally available clean main (`f5bb9a7`); remote freshness must be checked before opening/merging a PR.
- Changes have not been committed, pushed or merged. No message was sent to Amyn; this summary is ready for Ahmad to share.

## Evidence package

See `screenshots.md` for captioned screenshots, `reports/initial-traceability-report.json` and `reports/revised-traceability-report.json` for genuine browser downloads, and `validation/` for exact logs and the connected-browser checklist. `implementation-review.md` lists all changed files and review/commit commands.
