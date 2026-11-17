# How to fill in the reviewer columns

Companion to `docs/test_quality_rubric.md`, which holds the anchors. This one is about doing the pass:
what to open, what each column means, how long it takes, and five worked examples from the real
29 Oct 2026 run so you can calibrate before you start.

## What to open

Three sheets, 91 tests in total:

| Sheet | Tests | What it covers |
|---|---|---|
| `results/evidence_week9/adversarial_rubric.csv` | 30 | the Week 8 adversarial set |
| `results/evidence_week9/groupsim_rubric.csv` | 45 | the simulated group set |
| `results/evidence_week9/demo_rubric.csv` | 16 | the demo-readiness run on Ali's door-controller PDF |

They open in Excel or Sheets (UTF-8 BOM, so accented characters survive). Sort or filter freely; only the
`test_case_id` matters for identity.

**Start with `adversarial_rubric.csv`.** It has the widest spread of quality, so it calibrates you fastest.

## The four columns you fill

| Column | What you put in it |
|---|---|
| `reviewer_verifies` | 1–5: does the test exercise what the requirement says, and probe the finding it is tied to? |
| `reviewer_concrete` | 1–5: could a tester who has not seen this run it without inventing anything? |
| `reviewer_measurable` | 1–5: would two testers reach the same pass/fail verdict? |
| `reviewer_comment` | free text. Only needed when you override a suggestion or something is odd. |

Leave a row blank to skip it; `--score` only counts rows where all three numbers are present.

## The columns you read

The left block carries everything you need, so you never have to open another file:

`requirement_text` · `issue_type` (blank = a direct test, not tied to a finding) · `test_title` ·
`expected_result`

The middle block is the objective signals (`term_overlap`, `n_steps`, `expected_has_number`, …). You can
ignore these — they are what produced the suggestion. The one worth glancing at is `term_overlap`, because
it is the main reason a `suggested_verifies` can be wrong (see below).

`suggested_verifies` / `suggested_concrete` / `suggested_measurable` are a **rule-based prefill, not a
second opinion.** Nothing and nobody judged the test. Treat them as a starting point: agree, or type over
them. The point of the Week 10 pass is partly to find out how often they are wrong.

## Method

1. Read `requirement_text` first, then `issue_type`, then the test.
2. Score the test **as written**. Do not give credit for what it was clearly trying to do.
3. Score the three dimensions independently. A test can be perfectly concrete and still test the wrong thing.
4. Do not look at the suggested columns until you have your own number, or you will anchor on them.
5. Comment whenever you override, so Week 10 can work out *why* the rule was wrong.

Budget about **30–45 seconds per test** once you are warmed up, so roughly an hour for all 91. If that is too
much, do the 30 adversarial ones: that is enough to calibrate the buckets and is the set Week 11 re-runs.

## The one systematic bias to watch for

`suggested_verifies` is computed from how many of the requirement's words reappear in the test. On a
**stacked requirement** — two unrelated halves in one sentence — a good test addresses one half, so it can
only ever match about half the words, and the suggestion comes out low. Expect to override upwards there.
Examples 1 and 2 below are exactly this case.

The opposite bias also exists: a test can score 5 by reusing the requirement's vocabulary while testing
something beside the point. Nothing in the signals catches that, which is the main reason this pass is done
by a person.

---

## Worked examples

Real rows from `adversarial_rubric.csv`. The scores below are **my suggestions for calibration, not your
answers** — disagree freely, that is the point of the exercise.

### 1. TC-AD13-1 — suggested verifies **2**, should be about **5**

- **Requirement (AD13):** "The system shall keep audit logs for an appropriate period and ensure the configuration screen is intuitive."
- **Finding:** `missing_measure` on "an appropriate period"
- **Test:** *Audit log retention period* — expected: "Entries aged 364 and 365 days are present and the entry aged 366 days is removed (assumed threshold — confirm with requirement owner: 365 days retention)."

The suggestion is 2 because `term_overlap` is 0.22 — the test says nothing about the configuration screen,
which is the *other* half of this stacked requirement and belongs to a different finding. But the test probes
its own finding exactly: it picks a boundary, tests either side of it, and labels the assumption. **This is
the bias described above. Score it on the half it is responsible for.**

Suggested: verifies **5**, concrete **4** (two steps; a third would help), measurable **5**.

### 2. TC-AD13-2 — suggested verifies **2**, should be about **4**

- **Same requirement.** Finding: `untestable` on "intuitive".
- **Test:** *Configuration screen task-completion check* — expected: "At least 90% of tasks are completed unaided, each within 3 min (assumed criterion — confirm with requirement owner)."

Same low-overlap bias. Turning "intuitive" into a task-completion rate is the right move for an `untestable`
finding, and the criterion is marked as assumed. Not a 5 only because "tasks" is not enumerated, so two
testers could choose different tasks and get different results.

Suggested: verifies **4**, concrete **3**, measurable **4**.

### 3. TC-AD01-1 — suggested **5 / 5 / 5**, agree

- **Requirement (AD01):** "The gateway should retry a failed upload up to 3 times at 5-second intervals before raising an alert."
- **Direct test** (no finding — AD01 is one of the clean requirements).
- **Expected:** "Exactly 3 retries occur after the initial failure, each 5 s (±0.5 s) after the previous attempt, and exactly 1 alert is raised after the 3rd retry fails and not before."

Every number in the requirement is checked, a tolerance is given, and the "not before" clause closes the
obvious loophole. This is what a 15 of 15 looks like.

### 4. TC-AD14-2 — suggested concrete **3**, agree

- **Requirement (AD14):** "The controller shall respond to door requests in a timely manner and handle all possible error conditions, logging faults, retries, etc."
- **Finding:** `missing_measure` on "in a timely manner"
- **Expected:** "At least 99 of 100 responses arrive within 500 ms (assumed threshold — confirm with requirement owner)."

The expected result is excellent — a count, a bound and a marked assumption. Concrete is held down to 3 by
having only two steps: it does not say what a "door request" is or how to issue one.

Suggested: verifies **5** (override upwards, same stacked bias), concrete **3**, measurable **5**.

### 5. What a low `measurable` looks like

No real test in this run scored below 3 on `measurable`, because the validator rejects vague expected
results before they reach the sheet. The two that were rejected are in
`groupsim_testgen.json` under `rejected` — both used the word "correctly" on G29, and that requirement ended
up with no test at all. Worth reading those two as the boundary case: they are what a 1 or 2 would have been.

---

## When you have finished

```
python scripts/make_rubric_sheet.py --score results/evidence_week9/adversarial_rubric.csv
```

It prints your distribution, the suggested distribution, and the agreement between them: how many rows match
exactly on all three dimensions, the mean difference in total, and how many are within one point. That
agreement figure is the Week 10 deliverable — it is what says whether the prefill is worth keeping and how
the bucket rules should move.

Add `--summary-json results/evidence_week9/<name>_rubric_scored.json` to save it.

## Two things worth doing while you are in there

- **Inter-rater check (Week 10, superseded procedure).** Use the blind sheets in
  `results/evidence_week10/rubric_pass/`: 30 tests, both raters independently, with steps shown and no
  suggested scores. Then `make_rubric_sheet.py --compare rater_A.csv rater_B.csv --key sample_key.csv`.
  See `docs/week10_11_evaluation.md`. Two reviewers who disagree by two points or more are a sign the anchors
  need rewording, not that one of them is wrong.
- **Note any test you would reject outright.** The rubric measures quality on a scale; it has no "reject"
  value. If several tests deserve one, that is a finding for Week 11.
