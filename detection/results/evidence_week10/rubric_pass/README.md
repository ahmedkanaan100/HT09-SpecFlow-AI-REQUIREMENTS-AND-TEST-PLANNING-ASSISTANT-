# Week 10 rubric pass

| File | What it is |
|---|---|
| `rater_A.csv` (Amyn), `rater_B.csv` (Ali) | The 30 sampled tests with each rater's scores. **They currently hold stand-in scores**, not human ratings: replace each with the real, blind scores. |
| `sample_key.csv` | Suggested (rule-based) scores for the same 30 tests. Do not open before scoring. |
| `rater_comparison.json` | `make_rubric_sheet.py --compare` on the two sheets. Marked `"simulated": true` while the sheets hold stand-ins. |

## About the stand-in scores

- **A (for Amyn):** each test read against the anchors in `docs/rubric_scoring_guide.md`. One point off for an
  assumed threshold or a chosen interpretation (Verifies), a proxy for a subjective requirement (Verifies), setup
  given only by example (Concrete), and coarse timing (Measurable). Every score below 5 has a comment.
- **B (for Ali):** the same anchors read more strictly. Substantive assumptions lose a further point, as do
  manual timing, details the test invents in its expected result, and sampling fewer items than the requirement
  says. Two items differ by 2 points (TC-AD11-2, TC-G16-2), which exercises the adjudication step.

They show the procedure working. They are not evidence of agreement between people, and the MCR IV report labels
them as simulated.

## What the stand-ins already show about the method

Exact agreement is 80–90% per dimension, but weighted kappa is only 0.37–0.62, because nearly every score is a 5.
This is the known kappa paradox: when one category dominates, chance agreement is high and kappa is depressed. The
real pass will have the same ceiling, so report exact and within-one agreement next to kappa.

## The real pass

1. Each rater clears the `rater_verifies`, `rater_concrete`, `rater_measurable` and `rater_comment` columns of
   their own sheet and scores the 30 tests blind (without opening `sample_key.csv`).
2. From `detection/`, regenerate the comparison:

```
python scripts/make_rubric_sheet.py --compare results/evidence_week10/rubric_pass/rater_A.csv \
    results/evidence_week10/rubric_pass/rater_B.csv --key results/evidence_week10/rubric_pass/sample_key.csv \
    --summary-json results/evidence_week10/rubric_pass/rater_comparison.json
```

The regenerated file has no `"simulated"` flag, which is how the MCR IV builder tells real scores from stand-ins.
