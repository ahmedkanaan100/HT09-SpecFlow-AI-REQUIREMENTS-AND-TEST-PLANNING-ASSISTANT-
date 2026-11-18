# Student B — MCR IV Weeks 10–11 technical evidence

Completed and verified 17 November 2026. Khalid Kanaan, candidate detection. Base: main `57af602` (PR #11 merge); PR #7 independently verified merged. These are implementation results from this session, not evidence that the work existed earlier in Weeks 10–11.

## Week 10 progress

I compared the existing SequenceMatcher candidate detector with canonical token Dice similarity and a recall-oriented hybrid. I added optional method and threshold settings to the pipeline while preserving SequenceMatcher at 0.65 as the default. Tokenization retains negation, decimals and comparison operators, and differing values remain eligible for downstream conflict analysis. I also prepared a separate four-document segmentation dataset in the extraction team’s existing source-and-gold-span format.

## Week 11 progress

I evaluated all three candidate methods on 48 synthetic pairs at thresholds 0.60, 0.65, 0.70 and 0.80, retaining per-case false-positive and false-negative results. I added 15 automated test cases, including extraction-to-automatic-candidates-to-pair-analysis coverage and annotation validation. The final detection suite passed 287 tests with one optional test skipped; the extraction suite passed 124 tests. Ali’s scorer processed all four segmentation documents, finding 21 correct requirements and one false-positive note.

## Candidate results

Task: retrieve potentially duplicate **or conflicting** pairs; these are candidate-relevance metrics, not final LLM issue accuracy. The 48 examples have 30 relevant pairs and 18 unrelated/empty pairs. Twelve are legacy regression cases and 36 are new synthetic examples. New labels and lexical rules were authored in the same development session; there is no independent held-out benchmark. Do not compare these directly with MCR III’s duplicate-only 50% precision / 66.7% recall: task definition and dataset changed. The original dataset and evaluator are unchanged.

| Method | Threshold | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sequence | 0.65 | 17 | 9 | 13 | 9 | 0.654 | 0.567 | 0.607 |
| token | 0.65 | 23 | 8 | 7 | 10 | 0.742 | 0.767 | 0.754 |
| token | 0.70 | 23 | 1 | 7 | 17 | 0.958 | 0.767 | 0.852 |
| hybrid | 0.65 | 24 | 9 | 6 | 9 | 0.727 | 0.800 | 0.762 |

At the same 0.65 threshold, hybrid selected seven more relevant pairs than baseline without reducing false positives. Token at 0.70 is more selective on this particular development set; this does not justify changing the default without independent validation. All thresholds and separate splits are recorded in `student_b_mcr4_evidence/candidates.json`.

### False-positive / false-negative analysis

**sequence at 0.65:**
- FP: W9-10 (different action, none, score 0.8276); W9-12 (different object, none, score 0.8182); M4-21 (decoy-action, none, score 0.8276); M4-22 (decoy-object, none, score 0.8182); M4-23 (decoy-subject, none, score 0.7816); M4-29 (decoy-condition, none, score 0.9048); M4-30 (decoy-action, none, score 0.7711); M4-32 (decoy-object, none, score 0.8182); M4-34 (decoy-action, none, score 0.9206)
- FN: W9-04 (paraphrase, duplicate, score 0.3596); W9-05 (synonyms, duplicate, score 0.3590); M4-01 (reordered, duplicate, score 0.4242); M4-02 (reordered, duplicate, score 0.3846); M4-03 (aliases, duplicate, score 0.5556); M4-04 (aliases, duplicate, score 0.5909); M4-06 (reordered, duplicate, score 0.5536); M4-07 (reordered, duplicate, score 0.2340); M4-09 (paraphrase, duplicate, score 0.3168); M4-10 (paraphrase, duplicate, score 0.1284); M4-19 (reordered, conflict, score 0.3929); M4-20 (paraphrase, conflict, score 0.2759); M4-36 (numeric-equivalence, conflict, score 0.3604)
- Selected by true relation: duplicate 9/19, conflict 8/11, none 9/18.

**token at 0.65:**
- FP: W9-10 (different action, none, score 0.6667); W9-12 (different object, none, score 0.6667); M4-21 (decoy-action, none, score 0.6667); M4-22 (decoy-object, none, score 0.6667); M4-23 (decoy-subject, none, score 0.6667); M4-29 (decoy-condition, none, score 0.8000); M4-32 (decoy-object, none, score 0.6667); M4-34 (decoy-action, none, score 0.6667)
- FN: W9-04 (paraphrase, duplicate, score 0.4000); W9-05 (synonyms, duplicate, score 0.5000); M4-09 (paraphrase, duplicate, score 0.0000); M4-10 (paraphrase, duplicate, score 0.0000); M4-20 (paraphrase, conflict, score 0.2000); M4-35 (numeric-equivalence, duplicate, score 0.4000); M4-36 (numeric-equivalence, conflict, score 0.4286)
- Selected by true relation: duplicate 14/19, conflict 9/11, none 8/18.

**token at 0.70:**
- FP: M4-29 (decoy-condition, none, score 0.8000)
- FN: W9-04 (paraphrase, duplicate, score 0.4000); W9-05 (synonyms, duplicate, score 0.5000); M4-09 (paraphrase, duplicate, score 0.0000); M4-10 (paraphrase, duplicate, score 0.0000); M4-20 (paraphrase, conflict, score 0.2000); M4-35 (numeric-equivalence, duplicate, score 0.4000); M4-36 (numeric-equivalence, conflict, score 0.4286)
- Selected by true relation: duplicate 14/19, conflict 9/11, none 1/18.

**hybrid at 0.65:**
- FP: W9-10 (different action, none, score 0.8276); W9-12 (different object, none, score 0.8182); M4-21 (decoy-action, none, score 0.8276); M4-22 (decoy-object, none, score 0.8182); M4-23 (decoy-subject, none, score 0.7816); M4-29 (decoy-condition, none, score 0.9048); M4-30 (decoy-action, none, score 0.7711); M4-32 (decoy-object, none, score 0.8182); M4-34 (decoy-action, none, score 0.9206)
- FN: W9-04 (paraphrase, duplicate, score 0.4000); W9-05 (synonyms, duplicate, score 0.5000); M4-09 (paraphrase, duplicate, score 0.3168); M4-10 (paraphrase, duplicate, score 0.1284); M4-20 (paraphrase, conflict, score 0.2759); M4-36 (numeric-equivalence, conflict, score 0.4286)
- Selected by true relation: duplicate 15/19, conflict 9/11, none 9/18.

Errors show that repeated templates, changed subjects/actions and condition words remain lexical decoys. General paraphrases and unit equivalences such as one minute versus 60 seconds are still missed. Numerical or negation changes can be true conflict candidates and must not be suppressed merely because the pair is nonduplicate. The hybrid is a screening improvement on this set, not semantic conflict resolution.

## Ali’s segmentation dataset

Folder: `data/segmentation_mcr4_student_b/`. Gold files: `access.gold.json`, `paragraphs.gold.json`, `numbered.gold.json`, `mixed.gold.json`, with the four corresponding source files, `manifest.json`, `validate.py` and README.

Definition confirmed from `docs/segmentation_eval.md` and Ali’s evaluator: identify individual normative obligations and source boundaries, including separate repeated-modal compound clauses. IDs are stable annotation IDs; offsets are Unicode code points, end exclusive. The set has 21 requirement labels and eight non-requirement traps. It covers same-paragraph sentences, compounds, numbered lists, Markdown, ambiguous wording, notes, questions, captions, negation and decimal/Unicode values.

The labels were authored before the extractor was run; SHA-256 source/gold checksums protect reproducibility. They remain **synthetic provisional labels awaiting Khalid and an independent annotator’s review**, not the official frozen team benchmark. Amyn’s existing draft in `data/eval_set/` was not modified. Do not assert human annotation or inter-rater agreement that has not happened.

Ali’s unmodified scorer reports 22 predictions, 21 gold, 21 correct, one false positive, zero wrong boundaries and zero misses. Strict micro P **0.955**, R **1.000**, F1 **0.977**; lenient F1 **0.977**, macro F1 **0.977**. The false positive is the blockquote note in `mixed.md`. Its strict rule accepts exact span **or whitespace-normalized text**, not offset-only matching. No documents were skipped.

## Test evidence and exact commands

Python **3.12.16** was used. The repository says >=3.10 but current extraction contains Python 3.12 f-string syntax. The older local Python 3.9 environment failed an existing test before changes. A separate environment was created without editing teammates’ code. Package versions are recorded in `student_b_mcr4_evidence/environment.txt`.

Actual interpreter used: `/Users/khalidkanaam/Documents/Codex/2026-11-05/referenced-chatgpt-conversation-this-is-an-2/work/mcr4-py312/bin/python`. For replay, set:

```sh
MCR4_PYTHON=/Users/khalidkanaam/Documents/Codex/2026-11-05/referenced-chatgpt-conversation-this-is-an-2/work/mcr4-py312/bin/python
```

From the repository root, the equivalent exact test invocations and environment are:

```sh
cd detection
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=../extraction "$MCR4_PYTHON" -m pytest -q -ra -p no:cacheprovider
cd ../extraction
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../detection "$MCR4_PYTHON" -m pytest -q -p no:cacheprovider
cd ..
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=extraction:detection "$MCR4_PYTHON" data/segmentation_mcr4_student_b/validate.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=extraction:detection "$MCR4_PYTHON" extraction/scripts/evaluate.py --dataset data/segmentation_mcr4_student_b --out reports/student_b_mcr4_evidence/segmentation.json
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=extraction:detection "$MCR4_PYTHON" detection/scripts/evaluate_candidates_mcr4.py --output reports/student_b_mcr4_evidence/candidates.json
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=extraction:detection "$MCR4_PYTHON" extraction/scripts/check_contract.py
```

Actual subprocess argument arrays, working directories and exit codes are in `commands.json`; the harness resolved PYTHONPATH entries to absolute paths. Raw text logs accompany JSON results. The main baseline was run separately from a clean `git archive origin/main` snapshot using the same Python environment.

- Main baseline detection: **272 passed, 1 skipped**.
- Updated detection: **287 passed, 1 skipped** (15 additional cases).
- Complete extraction suite: **124 passed**.
- Optional skip: LangChain is not installed (`tests/test_assistant.py:85`). No live LLM accuracy or paid API run is claimed.
- Cross-module check: all seven checks pass, covering schema mirror, 186 records from 34 documents, candidate schema, downstream detection, API pass-through and UI field contract.
- Frontend test attempt: `npm ci --cache <workspace>/work/npm-cache` could not start because `npm` is not installed. Browser/frontend automated tests were not run. No frontend source was changed.

## Difficulties and responses

Character overlap missed reordered and differently worded obligations. Token aliases/order-independent overlap improve retrieval on these examples, while max-score hybrid retains baseline candidates. Template decoys still require Student C’s confirmation. A hard numeric/negation filter would discard conflicts, so those features are retained rather than used as exclusions. Synthetic labels cannot establish production accuracy; independent review and a future held-out set are required. Existing segmentation blockquote behavior was recorded rather than patched in Ali’s module. Python environment compatibility was handled separately. The GitHub connector lacked repository access, but the local authenticated GitHub CLI had WRITE permission and was used for GitHub operations.

## Week 12 next steps

Have Khalid and an independent annotator review the provisional source/gold spans and pair relations, record disagreements, and freeze reviewed versions/checksums. Coordinate with Ali on the blockquote-note error and compare candidate counts/runtime on representative extraction output. Evaluate a genuinely held-out, human-authored set before selecting a runtime method/threshold.

## Week 13 next steps

Assess bounded unit normalization and broader paraphrase retrieval without losing conflict pairs; measure false-positive costs and pair growth. Coordinate with Student C on downstream duplicate/conflict recall, and with Student D on any future method controls only after the team agrees on the API contract. Run the frontend suite in a Node-enabled environment and capture a team demo.

## Evidence capture instructions

1. GitHub: open the new PR, capture its title/branch/base and the Files changed tab showing Student B files, the small candidate configuration handoff and separate segmentation folder. Capture Checks only after the actual status is available; local green tests are not a claim of green GitHub CI.
2. Terminal: activate Python 3.12, run the exact commands above, then use macOS Shift–Command–4 to capture each command with its result: detection test summary, extraction test summary, candidate comparison, segmentation validator/scorer and contract checks. Include enough context to identify the command and repository.
3. Dataset: capture `mixed.gold.json` with its source text and validator result, and the known false-positive report row. Do not edit screenshots or hide misses/false positives. No new screenshots were taken by this task; the checked-in text/JSON evidence is the captured run output.

## Message to send Ali

Use `data/segmentation_mcr4_student_b/` on branch `feature/student-b-mcr4-evaluation`. The exact gold filenames are `access.gold.json`, `paragraphs.gold.json`, `numbered.gold.json` and `mixed.gold.json`. Fetch/check out the branch after saving local changes, or download this folder from the PR. Run `python data/segmentation_mcr4_student_b/validate.py`, then `python extraction/scripts/evaluate.py --dataset data/segmentation_mcr4_student_b --out reports/student_b_mcr4_evidence/segmentation.json` using Python 3.12+. The set is ready for scoring but its synthetic labels still need our review before being called official. After the approved merge, it will be available on main.

## Scope and review status

Only Student B candidate selection, new datasets/validation/tests/docs/evidence, and the minimal configuration handoff in Student C’s pipeline were changed. No extractor, frontend, existing team evaluation draft or candidate schema was replaced. The pre-existing untracked `detection/get-pip.py` was excluded. This work is submitted for review; merging requires the user’s approval.
