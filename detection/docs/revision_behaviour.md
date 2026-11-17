# What happens when a revised document is uploaded

**One page, four modules, one story.** Written because the modules had been describing this differently:
Student A's versioning, Student B's candidate pairs, Student C's detection and Student D's UI each
needed the same answer and did not have one written down. This file is that answer. If any module's
behaviour changes, change it here first.

Owners: Student A (requirement IDs and change types) · Student C (what is re-run, what is flagged) ·
Student D (what the reviewer sees) · Student B (which pairs are re-judged).

---

## There are two modes, and the upload decides which

| | **Full re-analysis** (default) | **Incremental revision** (opt-in) |
|---|---|---|
| How it is triggered | any upload | the "Upload as a revision of the current document" checkbox, `as_revision=true`, or `--revision` |
| Who built it | Student D (Ahmad), merged as PR #3 | Student C (Amyn) |
| What goes to the LLM | every requirement in the new document | only added and modified requirements, plus the candidate pairs that touch them |
| Previous version | archived | archived |
| Decisions on unchanged requirements | re-run, so a pending item may be regenerated | untouched |
| Decisions on changed requirements | dropped | **kept and flagged for re-review** |
| Cost on a small edit | full document | typically 2 calls instead of 8 |
| API reports | `"mode": "full"` | `"mode": "revision"` |

Both modes archive the previous version to the `versions` table, and **neither mode ever changes a
reviewer's decision by itself.** That is the rule the whole design rests on: a decision is a human's,
and software may only mark it as needing another look.

**Which should a reviewer use?** Incremental when the document is a genuine revision of the one already
loaded and the earlier review is worth keeping. Full when the document is unrelated, or when the review
so far should be discarded. The default is full because that is the safe answer when nobody has said.

---

## How a requirement is matched across versions

Student A's extractor derives each requirement ID from a content hash. Two consequences the other
modules have to live with:

1. **An unchanged requirement keeps its ID**, so its findings, tests and decisions follow it for free.
2. **An edited requirement does not.** Changing the text changes the hash, so the old ID disappears and
   a new one appears. The diff therefore reports *one removed and one added*, not one modified.

`classify_changes` uses Student A's `change_type` field when the extractor supplies one, and otherwise
compares by ID. So the `modified` class is real and used, but with content-hash IDs it only appears when
the extractor says so. **Open item:** matching edited requirements by text similarity so an edit reads as
`modified` rather than `removed + added`. Agreed as Student A + Student C work; until then, an edit shows
as a removal (with its reviewed items flagged) and an addition (freshly analysed).

---

## What happens to each item, in incremental mode

| The requirement was… | Pending findings and tests | Reviewed findings and tests |
|---|---|---|
| unchanged | kept, not re-run | kept, untouched |
| modified | re-analysed; stale pair findings deleted | **kept**, flagged `requirement_modified`, or `evidence_no_longer_in_text` when the quoted evidence has gone |
| added | newly analysed | n/a |
| removed | deleted | **kept**, flagged `requirement_removed` for the audit trail |

A flag is a note, never an edit: `status` is unchanged, and the moment the reviewer acts on the item the
flag clears (`clear_flag` runs on every reviewer update).

---

## What the reviewer sees

- **The finding itself** carries an orange `Needs re-review: <reason>` banner. The reasons are mapped to
  plain English in `specflowAdapter.ts` (`REREVIEW_LABELS`).
- **The Traceability tab** lists the archived versions, with the note that decisions against them are kept
  and that the ones that no longer apply are flagged.
- **The upload summary** states which mode ran and the counts, e.g. *"Revision applied: 1 modified,
  1 added, 1 removed, 15 unchanged. Only changed requirements were re-analysed."*

## Where this lives in the code

| Thing | Where |
|---|---|
| Change classification | `specflow_detect/versioning.py` (`classify_changes`, `filter_pairs_for_revision`) |
| Incremental run | `specflow_detect/service.py` (`run_revision`) |
| Full run and archiving | `specflow_detect/service.py` (`run_full_pipeline`), `storage.py` (`_reconcile_requirements`, `archive_current`) |
| Flags | `storage.py` (`flag_item`, `clear_flag`, `get_trace_flags`) |
| API | `POST /api/analyze` (`as_revision`), `GET /api/versions`, `mode` in the response |
| UI | `page.tsx` (summary and archived versions), `FindingCard.tsx` (the banner) |
| Tests | `tests/test_versioning.py` (10 cases, both modes) |
