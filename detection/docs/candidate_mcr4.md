# Student B MCR IV candidate screening

## Integration and compatibility

Ali's extractor emits requirement records with stable IDs, text and source offsets. `Detector.run()` prechecks those records, deduplicates IDs and builds the eligible set. It automatically calls Student B's candidate generator only when `candidate_pairs is None`. Student C then validates/deduplicates pairs, builds pair prompts, runs duplicate/conflict analysis and validates findings. Revision context still participates but only pairs touching a rechecked requirement are retained. Explicit supplied pairs, including `[]`, keep their existing semantics.

The existing `normalize`, `similarity_score` and default `detect_candidates(requirements, threshold=0.65)` behavior is unchanged. Candidate schema keys remain `id_a`, `id_b`, `similarity`, `suspected_type`. The historical `suspected_type="duplicate"` remains an upstream hint for compatibility; it is not a duplicate verdict and does not remove conflict analysis. Defaults remain SequenceMatcher at 0.65; no frontend/API contract changes.

Opt in from Python:

```python
from specflow_detect.pipeline import DetectConfig, Detector
config = DetectConfig(candidate_method="hybrid", candidate_threshold=0.65)
result = Detector(client, config).run(requirement_records)
```

Standalone: `detect_candidates(requirements, threshold=0.70, method="token")`. Valid methods are `sequence`, `token`, `hybrid`. Config validates method/threshold before a run; config is recorded in run JSON. New dataclass fields are appended to preserve existing positional field order.

## Methods

- sequence: unchanged character SequenceMatcher with existing normalization.
- token: case-folded Unicode word/decimal/comparator tokens, stopword removal, a small explicit lexical alias table (for example software/application→system, keep→retain, sec/s→second), and Sørensen–Dice overlap of token sets. Reordering does not change its score.
- hybrid: maximum of the two scores, equivalent to accepting either signal at the chosen threshold. This favors recall and can retain template-based false positives. Scores are lexical similarities, not calibrated probabilities.

Negation, decimal values and comparator tokens survive tokenization. No equality check rejects different numeric values, and no polarity check removes negation pairs: these may be important conflicts. Empty or punctuation-only inputs never produce candidates, even at threshold zero. Pure negation-only text is not a meaningful requirement but valid pipeline records are already prechecked.

Limits: finite alias vocabulary, no embeddings, no general semantic inference or unit conversion (60 seconds vs one minute remains difficult), no quantitative conflict proof, and quadratic all-pairs enumeration. Both methods can miss paraphrases and select unrelated obligations with shared templates. Token sets lose multiplicity/order; e.g. logged/rejected roles may change meaning without changing overlap. Final issue classification belongs to Student C.

## Evaluation

`detection/data/candidate_mcr4_pairs.json`: 48 synthetic pairs (12 Week 9 regression pairs plus 36 new development examples), stable case IDs, categories and relation labels. A **relevant candidate** is either duplicate or conflict; unrelated pairs are negative. The two original Week 9 negation/numeric nonduplicate cases are therefore relevant for this comparison. Original duplicate-only Week 9 data/script remain unchanged; the historic 50%/66.7% scores must not be directly compared with the new task/dataset as an improvement claim.

No held-out or independently human-reviewed benchmark is claimed. This dataset was authored during the same development session as the method and requires review. The reported results are descriptive; the runtime default is not selected/tuned from them.

```sh
python detection/scripts/evaluate_candidates_mcr4.py --output reports/student_b_mcr4_evidence/candidates.json
```

Reports all four thresholds and all three methods, aggregate and per split, with TP/FP/FN/TN, precision, recall, F1, relation-level selected counts and per-case errors. FN/FP analysis and results are in `reports/student_b_mcr4.md`. The legacy Week 9 command remains supported.
