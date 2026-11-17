# Test-case quality rubric (draft v1)

Owner: Student C (Amyn Jiwani) · Drafted Week 8 · For group scoring in Week 10

`docs/test_validity.md` defines when a generated test is **well formed** — the validator in `testgen.py`
enforces it and rejects anything that fails. This rubric answers the separate question: **is the test any good?**
A test can be perfectly well formed and still be useless, so only a reviewer can settle it.

Three dimensions, each scored **1–5**. Total 3–15.

| Score | Meaning |
|---|---|
| 12–15 | Usable as written |
| 9–11 | Usable after a small edit |
| 3–8 | Needs rewriting or rejecting |

---

## D1 · Verifies the requirement

Does the test exercise what this requirement actually says, and — when it is tied to a finding — does it
probe that specific issue?

| Score | Anchor |
|---|---|
| 5 | Tests exactly the behaviour the requirement states. If tied to a finding, it targets that issue directly (e.g. for a `missing_measure` finding it measures the quantity the requirement left out). |
| 4 | Tests the right behaviour, but a secondary aspect of the requirement is left uncovered. |
| 3 | Related to the requirement but tests around it rather than the stated behaviour. |
| 2 | Touches the same feature area; would pass even if the requirement were violated. |
| 1 | Tests something else, or is linked to the wrong requirement or finding. |

## D2 · Concrete

Could a tester who has not seen this conversation run it without inventing anything?

| Score | Anchor |
|---|---|
| 5 | Preconditions name the setup and data; every step is an executable action; nothing is left to the reader. |
| 4 | Runnable, but one setup detail has to be inferred. |
| 3 | The shape is right; two or more details must be filled in before it can run. |
| 2 | Reads as an intention rather than a procedure ("verify the dashboard works"). |
| 1 | Contains a placeholder (`TBD`, `<value>`, "etc.") or has no usable steps. |

## D3 · Measurable expected result

Would two testers reach the same pass/fail verdict?

| Score | Anchor |
|---|---|
| 5 | A value, count, tolerance or named observable state, stated so the verdict is unarguable ("all 20 loads complete in at most 3.0 s"). |
| 4 | Objective, but the threshold or the sample size is implied rather than stated. |
| 3 | An observable state with no quantity ("the entry is still present"). Workable, but two testers could still differ. |
| 2 | Mostly subjective, with one objective element. |
| 1 | Subjective ("the page loads quickly", "behaves correctly"). |

**Assumed thresholds.** When a requirement gives no number, the generator proposes one and marks it
*"assumed threshold — confirm with requirement owner"*. A marked assumption does **not** lose points: the
assumption is visible and the reviewer can confirm it. An **unmarked** invented number scores at most 3,
because the tester cannot tell it was invented.

---

## How to score

1. Generate the sheet: `python scripts/make_rubric_sheet.py --run results/evidence_week9/<name>_testgen.json --db output/week9/<name>.db --out results/evidence_week9/<name>_rubric.csv`
2. Open the CSV. The left-hand columns carry the requirement, the finding and the test so you can score without
   switching files. `docs/rubric_scoring_guide.md` walks through the pass with five worked examples.
3. Fill in `reviewer_verifies`, `reviewer_concrete`, `reviewer_measurable` (1–5) and `reviewer_comment`.
4. Score the whole test as written. Do not give credit for what it was probably trying to do.
5. Re-run with `--score` to get the distribution and the agreement between reviewer and suggested scores.

### The suggested columns

`suggested_*` are **prefilled by rule, not by a human or a model**, from the objective signals in the sheet
(term overlap with the requirement, step count, numbers in the expected result, and so on). They exist to make
scoring faster and to give a number before the human pass happens. They are not a substitute for review, and
they are weakest exactly where judgement matters most — D1, where term overlap cannot tell whether a test
truly probes the issue.

Bucket rules, so a reviewer can see why a suggestion came out as it did:

| Dimension | Rule |
|---|---|
| verifies | share of the requirement's content words appearing in the test: ≥0.55 → 5, ≥0.40 → 4, ≥0.25 → 3, ≥0.12 → 2, else 1. A 5 also needs the finding's evidence wording to appear (or the test to be a direct one). Untraceable → 1. |
| concrete | placeholder or no steps → 1; ≥3 steps + ≥1 precondition + every step ≥5 words → 5; ≥3 steps + ≥1 precondition → 4; ≥2 steps → 3; otherwise 2. |
| measurable | vague wording in the expected result → 2 (1 with no number); number or comparator **and** a named state → 5; number or comparator alone → 4; state alone → 3; otherwise 2. |

## Known limits of this draft

- The signals are lexical. A test can score 5 on D1 by reusing the requirement's words while testing the wrong thing.
- **Known systematic bias, seen in the 29 Oct pilot:** on a *stacked* requirement the overlap is measured against the
  whole sentence, but a correct test addresses only the half its finding belongs to, so it can match at most about half
  the words and D1 comes out two or three points too low (TC-AD13-1 and TC-AD13-2 are the clearest cases). Override
  upwards there. The fix for Week 10 is to measure overlap against the finding's evidence span and its sentence clause
  rather than the whole requirement.
- D1 and D3 interact: tests for `untestable` findings necessarily propose a criterion, so they can look weaker on D1.
- Thresholds have not been calibrated against human scores yet. Week 10 compares the reviewer columns against the
  suggestions and adjusts the buckets.
- Two reviewers have not yet scored the same sheet, so inter-rater agreement is unknown. Worth doing once on a
  20-test sample at the Week 10 sync.
