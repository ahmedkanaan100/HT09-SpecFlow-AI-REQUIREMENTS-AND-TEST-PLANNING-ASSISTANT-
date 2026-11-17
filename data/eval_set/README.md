# Student B annotated evaluation set v1 (DRAFT)

**Status:** DRAFT, prepared by Student C (Amyn Jiwani) on 15 Nov 2026 because Student B (Khalid Kanaan) was
unavailable. Khalid owns this set. It is **not** the official evaluation set until the review steps below are done.

## What it is

Two new documents in one domain (a public EV-charging network), written for this set and never used while
building any module. The second document is an addendum by "another team", which is where real duplicates and
conflicts come from.

| Document | Style | Requirements | Labelled traps |
|---|---|---|---|
| `charging_srs.txt` | Numbered sections, plain sentences | 14 (CHA01–CHA14) | 4 (conventions, "will", rationale, question) |
| `operator_addendum.md` | Markdown bullets, a blockquote note | 8 (OPE01–OPE08) | 2 (note using "should", "will") |
| **Total** | | **22** | **6** |

22 is two more than the milestone sheet's 18–20, so that three duplicate and three conflict pairs fit.

## Labels (draft)

| Issue type | Labels | Where |
|---|---|---|
| duplicate_meaning | 3 pairs | CHA12~OPE08, CHA01~OPE01, CHA08~OPE05 |
| potential_conflict | 3 pairs | CHA03~OPE04, CHA04~OPE02, CHA06~OPE03 |
| missing_measure | 3 | CHA05 "promptly", OPE06 "shall be high", OPE07 "load quickly" |
| untestable | 2 | CHA10, OPE07 (stacked with missing_measure) |
| ambiguous | 1 | CHA11 |
| clean | 11 of 22 requirements | including 3 decoy pairs |

It is pair-heavy on purpose. This is the Student B set, and Ali's `self_annotated_v1` documents are expected to
supply most single-requirement labels when the two are merged.

## Pair design (adversarial for candidate detection)

Similarities are computed by `similarity_score` in `build_gold.py`, not typed in. The detector's threshold is 0.65.

| Pair | Relation | Similarity | Detector proposes it? | Why it is hard |
|---|---|---|---|---|
| CHA12~OPE08 | duplicate | 0.88 | yes | the easy positive |
| CHA01~OPE01 | duplicate | 0.41 | **no** | paraphrased: "presented" vs "tapped", "3 seconds" vs "3 s" |
| CHA08~OPE05 | duplicate | 0.50 | **no** | paraphrased: "every 60 seconds" vs "once a minute" |
| CHA03~OPE04 | conflict | 0.89 | yes, as a "duplicate" | one phrase flips the behaviour (release vs keep locked) |
| CHA04~OPE02 | conflict | 0.54 | **no** | start tariff vs end tariff |
| CHA06~OPE03 | conflict | 0.38 | **no** | 15 minutes vs half an hour, no shared wording |
| CHA06~CHA07 | none (decoy) | 0.89 | yes | same template, different action (fee vs alert) |
| CHA08~CHA09 | none (decoy) | 0.91 | yes | same template, different condition (idle vs charging) |
| CHA13~CHA14 | none (decoy) | 0.83 | yes | same template, different subject (card vs operator account) |

At 0.65 the detector finds 2 of 6 real pairs, and 3 of its 5 candidates are decoys. That is the point: a
character-similarity score separates "about the same thing" from "unrelated", not "same meaning" from
"different meaning". The detection gold file still offers the four missed pairs to the confirmation step
(`suspected_type: "unknown"`), so detection and candidate detection are scored separately.

## Files

| File | For |
|---|---|
| `charging_srs.txt`, `operator_addendum.md` | the documents |
| `*.gold.json` | Ali's segmentation gold (`docs/segmentation_eval.md` format) |
| `../../detection/data/annotated_eval_set_v1_DRAFT.json` | issue and pair labels, detection format; same IDs and texts |
| `annotation_sheet_blind.csv`, `pair_sheet_blind.csv` | the same items with **no labels**, for independent annotators |
| `build_gold.py` | the single source of every span and label; regenerates all of the above |

## Review steps before this becomes official

1. **Khalid and one other annotator label the blind sheets before opening the draft labels.** If Khalid only
   reviews the draft, the set has one labeller, and that labeller owns the detection module it scores.
2. Compare each sheet with the draft, compute Cohen's kappa per issue type, and settle disagreements in
   `detection/docs/disagreements.md`.
3. Edit `ANNOTATIONS` / `PAIR_DESIGN` in `build_gold.py`, run it, and drop `_DRAFT` from the detection filename
   (update `tests/test_datasets.py` to match).
4. Freeze: record the SHA-256 of the files, and tune nothing against them afterwards.

Borderline calls to look at first: CHA10 (untestable vs missing_measure), OPE06 (missing_measure vs untestable),
CHA11 (no deadline, but not missing_measure under the AD17 rule), and CHA06~OPE03 ("idle fee" = "billed for
overstaying"?).

## Checked on 15 Nov 2026

```
python data/eval_set/build_gold.py
cd extraction && python scripts/evaluate.py --dataset ../data/eval_set
cd detection  && python -m pytest -q
cd detection  && python scripts/run_detection.py --gold data/annotated_eval_set_v1_DRAFT.json --client mock
```

- Segmentation (Ali's extractor): 22/22 found, strict F1 0.978. The one error is the blockquote note read as a
  requirement, the same known error recorded for `thermostat.md` in `self_annotated_v1`.
- Detection tests: 188 passed, 1 skipped, including two new tests for this set.
- Mock pipeline run: 22/22 requirements and 9/9 pairs checked, ungrounded-evidence rate 0.0. Mock scores are
  plumbing checks only.

## Limits

- Drafted by one person, who owns the detection module, and written with help from the same model family the
  pipeline uses, which may make the text easier for it than a human-written specification.
- 22 requirements is small: one error moves a pair type's recall by 33 points.
- Text and Markdown only; no PDF or DOCX layout.
