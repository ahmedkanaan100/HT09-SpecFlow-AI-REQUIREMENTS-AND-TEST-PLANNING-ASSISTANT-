# Week 10 rubric pass

| File | What it is |
|---|---|
| `rater_A.csv`, `rater_B.csv` | **The real pass.** Blank. Amyn and Ali (second rater) each score their own copy, blind. |
| `sample_key.csv` | Suggested (rule-based) scores for the same 30 tests. Do not open before scoring. |
| `rater_A_SIMULATED.csv`, `rater_B_SIMULATED.csv` | **Stand-ins**, written by Claude on 15 Nov 2026 while Ali was ill. |
| `rater_comparison_SIMULATED.json` | `make_rubric_sheet.py --compare` on the stand-ins. Marked `"simulated": true`. |

## How the stand-ins were made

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

```
python scripts/make_rubric_sheet.py --compare results/evidence_week10/rubric_pass/rater_A.csv \
    results/evidence_week10/rubric_pass/rater_B.csv --key results/evidence_week10/rubric_pass/sample_key.csv \
    --summary-json results/evidence_week10/rubric_pass/rater_comparison.json
```

When `rater_comparison.json` exists, the MCR IV builder uses it in place of the simulated file.
