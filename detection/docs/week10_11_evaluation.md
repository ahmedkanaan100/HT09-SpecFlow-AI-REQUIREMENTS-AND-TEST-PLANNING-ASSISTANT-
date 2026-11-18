# Weeks 10–11: measurement, error analysis, targeted change, freeze

Owner: Student C (Amyn Jiwani). Everything here is reproducible from files in the repository.

## What was measured, and how

| Milestone item | Command | Output |
|---|---|---|
| Precision / recall with a 95% interval, per set and pooled | `scripts/evaluate_week10.py` | `results/evidence_week10/week10_metrics.json` |
| Unsupported-claims rate (from the grounding check) | same | `unsupported_claims` per set |
| Response time / latency distribution | same, `--call-log` | `latency` (live calls only) |
| Reviewer agreement: model findings vs human labels | same | `agreement` (Cohen's kappa per issue type) |
| Batch data logging | same | `batch_audit` per run |
| Test-usefulness scoring (rubric pass) | `scripts/make_rubric_sheet.py --from-run ... --blind-dir` / `--compare` | `results/evidence_week10/rubric_pass/` |
| Targeted prompt change, measured | `scripts/run_week11_comparison.py --client anthropic` | `results/evidence_week11/anthropic/comparison.json` |
| Freeze | `scripts/freeze.py --check` | `FREEZE.json`, `tests/test_week10_11.py` |

Week 10 numbers are computed from the **29 Oct 2026 live runs** already saved in `results/evidence_week9/`
(claude-sonnet-5-5, 38 live calls); no new model call was needed. Reproduce:

```
python scripts/evaluate_week10.py \
  --set adversarial results/evidence_week9/adversarial_detection.json data/week8_adversarial_set.json \
  --set groupsim    results/evidence_week9/groupsim_detection.json    data/group_eval_set_SIMULATED.json \
  --call-log results/evidence_week9/call_log.jsonl --out results/evidence_week10/week10_metrics.json
```

Definitions:

- **Interval:** percentile bootstrap, 2,000 resamples, seed 20261115. The unit resampled is what a reviewer looks
  at: one requirement, or one candidate pair. With 31 labels the interval is wide, and that is the point of
  reporting it.
- **Kappa:** Cohen's kappa on the grid of (requirement × single-mode type) and (candidate pair × pair type);
  1 = the model and the human label agree on every cell. Because most cells are "no issue", kappa also rewards
  agreeing that a requirement is clean, which raw precision and recall do not.
- **Unsupported claim:** a finding the model proposed whose evidence was not verbatim in its own requirement,
  was taken from another requirement, or claimed a pair it was never shown. The validator removes these, so
  the rate reaching the reviewer is 0 by construction; the reported rate is the model's own.
- **Batch audit:** every checked requirement and pair appears in exactly one successful call, and every call
  carries run, batch, attempt, mode, model, prompt version, prompt hash, member ids, latency and tokens.

## Week 10 results (live, held out, detect_v1)

| | Precision | 95% CI | Recall | 95% CI | Kappa | Unsupported |
|---|---|---|---|---|---|---|
| Week 8 adversarial (25 req.) | 0.92 | 0.71–1.00 | 0.92 | 0.75–1.00 | 0.91 | 0 of 13 |
| Simulated group set (44 req.) | 0.89 | 0.77–1.00 | 0.94 | 0.83–1.00 | 0.91 | 0 of 20 |
| **Pooled (69 req., 31 labels)** | **0.91** | **0.80–1.00** | **0.94** | **0.84–1.00** | **0.91** | **0 of 33** |

Latency, 38 live calls: detection p50 3.2 s / p95 4.7 s per call (about 0.5 s per requirement); test
generation p50 8.5 s / p95 10.0 s per call. Both batch logs pass the audit.

## Error analysis

All five errors on the held-out sets, in two classes:

| Class | Cases | Pattern |
|---|---|---|
| Second issue dropped in a stacked requirement | AD12 (`it shall retry`), G27 (`the next level`) | The model reports the vague quantity and stops; the referent in the other clause is missed. Both false negatives. |
| missing_measure on a requirement with no vague word | AD17, G16 | The model files a missing deadline as missing_measure. Adjudicated as a false positive (`disagreements.md`, AD17). |
| Two types on one phrase | G21 | `all relevant information` filed as ambiguous as well as untestable. Left unaddressed in v2, to keep the change targeted. |

## Week 11: detect_v2

`prompts/detect_v2.md` = v1 word for word, plus two rules and two library-domain examples, one per error class
above. v1 is unchanged and stays the default until the live comparison has run. Safeguards, enforced in
`tests/test_week10_11.py`: every v1 line is in v2 in order; v2's examples pass the validator; no evaluation-set
evidence quote or requirement text appears in the added lines.

Because v2 is aimed at errors seen on the adversarial and simulated sets, those sets are no longer fully held out
for v2. `data/annotated_eval_set_v1_DRAFT.json` (Student B's set) was written after the change and is the
unseen check; it is reported separately.

## Validator: two findings of one type (G39)

In single mode a second finding of the same type is now kept when its quote does not overlap the first, with the
id suffix `-2`, at most two per type. Pair mode, overlapping quotes and a third finding are still rejected
(`duplicate_finding`). Scoring is unchanged: gold has one label per (requirement, type).

## Rubric pass

- **Bias fix:** on a requirement with two or more findings, "verifies" overlap is measured against the clause
  holding the finding's evidence. Over the 75 tests with saved steps, the 13 such tests rose from 3.62 to 4.00
  on average, and those at 3 or below fell from 6 to 2. One test moved down (TC-AD15-1, 5 to 4).
- **Blind sheets:** `results/evidence_week10/rubric_pass/rater_A.csv` and `rater_B.csv`, 30 tests, seed 10,
  worked examples excluded, with preconditions and steps and no suggested scores. `sample_key.csv` holds the
  suggestions; do not open it before scoring. Until the real pass, both sheets hold stand-in scores, and
  `rater_comparison.json` is marked `"simulated": true` (see that folder's README).
- **After scoring:** `python scripts/make_rubric_sheet.py --compare rater_A.csv rater_B.csv --key sample_key.csv`.

## Freeze

`FREEZE.json` holds the SHA-256 (CRLF normalised) of every prompt and schema. `python scripts/freeze.py --check`
exits 1 on any change. To switch the default to v2 after the live comparison: change
`DEFAULT_DETECT_PROMPT` in `specflow_detect/constants.py`, then `python scripts/freeze.py --write --note "..."`.
