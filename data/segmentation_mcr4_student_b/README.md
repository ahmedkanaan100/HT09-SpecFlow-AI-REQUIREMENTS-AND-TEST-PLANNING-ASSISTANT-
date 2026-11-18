# Student B MCR IV segmentation dataset for Ali

Status: synthetic, provisional ground truth proposed in the Student B development session on 2026-11-17. Human review by Khalid and an independent annotator remains pending. Do not label it independently annotated, held-out, or official. No extractor output was used to generate the labels. Source text and gold spans were authored before the first extraction run; checksums freeze this version for reproducibility, not as evidence of human approval.

This is **requirement segmentation/extraction**, not duplicate-pair detection: identify normative obligations and their verbatim source boundaries. It follows `docs/segmentation_eval.md` and works directly with Ali's existing `extraction/scripts/evaluate.py`. No extraction source files or scorer were changed. Amyn's `data/eval_set/` draft was left intact. Candidate-pair data is separately stored in `detection/data/candidate_mcr4_pairs.json`.

| Source document | Gold filename | Requirements | Non-requirements |
|---|---|---:|---:|
| access.txt | access.gold.json | 5 | 3 |
| paragraphs.txt | paragraphs.gold.json | 6 | 1 |
| numbered.txt | numbered.gold.json | 5 | 2 |
| mixed.md | mixed.gold.json | 5 | 2 |
| Total | | 21 | 8 |

The source files are UTF-8; offsets are Unicode code points, end exclusive. Gold `text` equals the exact source slice. `gold_id` is a stable annotation ID, not Ali's generated `requirement_id`; the extractor owns its own ID algorithm. Repeated-modal and semicolon compounds have one annotation per obligation, retaining verbatim clause text. Single-modal object lists stay one obligation. Vague "should" statements count as requirements; notes/questions/captions/intent are labelled non-requirements. Cases cover multiple requirements per paragraph, numbered and Markdown lists, negation, decimal values and Unicode units.

## Run from repository root with Python 3.12+

Activate your environment containing extraction and detection test dependencies. Then:

```sh
python data/segmentation_mcr4_student_b/validate.py
python extraction/scripts/evaluate.py --dataset data/segmentation_mcr4_student_b --out reports/student_b_mcr4_evidence/segmentation.json
```

The validator fails on missing files, bad offsets/text, overlaps, duplicate gold IDs, count mismatches and SHA-256 changes. It does not generate labels from predictions. If reviewers change a label, record their rationale and explicitly update the matching manifest checksum; never auto-relabel to make a test pass.

The scorer reports strict micro precision/recall/F1, lenient span-IoU F1, macro F1 and per-error rows. Its "strict" rule accepts exact offsets **or whitespace-normalized text**, as the existing format specifies; it is not offset-only. Review the report's `skipped` list: it must be empty.

First verified result: 22 predictions, 21 gold, 21 correct, 1 false positive (the blockquote note in mixed.md), 0 boundary errors, 0 misses; strict P 0.955, R 1.000, F1 0.977. This is one small synthetic set, not real-world accuracy.

## What Khalid should send Ali

"Use `data/segmentation_mcr4_student_b/` on `feature/student-b-mcr4-evaluation`. It contains `access.gold.json`, `paragraphs.gold.json`, `numbered.gold.json`, `mixed.gold.json` and their matching source files. Run the validator, then your existing scorer with `--dataset data/segmentation_mcr4_student_b`. Labels are provisional synthetic ground truth and need our independent review before we call the set official. The JSON report includes the known blockquote false positive."

Before the PR merges, Ali should fetch and check out the feature branch (after saving local work), or download only this folder from the PR branch. After approved merge, pulling main will make it available there. No need to replace Ali's extraction code.
