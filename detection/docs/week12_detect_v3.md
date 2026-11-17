# Week 12: detect_v3, a second look for the dropped second issue

Student C (Amyn Jiwani), 15 November 2026. Status: **run live 15 Nov; not adopted. detect_v2 stays the default.**
Evidence: `results/evidence_week12/anthropic/comparison.json` (the verdict as first printed, under R1 to R4 only, is kept in
`comparison_first_verdict_R1-R4.json`).

## Why

Week 11 showed that detect_v2 fixed the deadline-as-missing_measure false positives but not the other error
class: in a requirement with two issues, the model reports one (usually the missing_measure) and drops the second
(usually an ambiguity). AD12 and G27 were missed by both v1 and v2, although v1 already said "report every issue"
and v2 added a phrase-by-phrase procedure and an example. A third wording change is unlikely to help, so v3 changes
the **method**.

## What v3 does

| Stage | Prompt | Sent | Asks for |
|---|---|---|---|
| Main pass | `detect_v3.md`, which is `detect_v2.md` word for word (a test enforces it) | every requirement | all single-mode issues, as before |
| Second look | `second_look_v1.md` | only requirements that got at least one single-mode finding, and fewer than three types | only the types **not yet reported**, on a phrase that does not overlap any reported quote |
| Pair pass | unchanged | candidate pairs | unchanged |

Safeguards against the obvious risk, which is that asking "is there anything else?" invites invented issues:

- Requirements with no finding are never sent, so clean requirements are not exposed to the second look.
- The second-look prompt says an empty answer is expected for most requirements, and includes a "nothing more" example.
- A second-look finding is dropped unless its confidence is at least **0.70**, a value fixed in `DetectConfig.second_look_min_confidence` before any live run (the main pass keeps 0.50).
- The usual validator applies (verbatim quote, closed types). In addition, a repeat of an already-reported type, an overlap with a reported quote, or a second new finding of one type is rejected as `duplicate_finding`.
- If the second look fails or returns nothing for a requirement, the main-pass findings stand and the requirement is not marked as an error.
- Every second-look finding carries `prompt_version: "detect_v3/second_look_v1"`, so its effect can be measured on its own.

Cost: one extra call per batch of up to 8 flagged requirements, which is about 1 extra call per 20 to 25 requirements on the existing sets.

## The blind probe set

`data/week12_stacked_probe_set.json` (and `.txt`): 30 requirements written by a separate agent that was given only
the group's labelling definitions and the set's composition, with instructions not to open the repository, prompts,
data or results. It was written after both v3 prompt files were frozen, and neither prompt was changed after it
arrived.

| Family | Requirements | Labels | Purpose |
|---|---|---|---|
| stacked | 16 | 2 each (8 ambiguous + missing_measure, 4 ambiguous + untestable, 4 missing_measure + untestable) | can the second issue be recovered? |
| single_with_lure | 8 | 1 each, plus a phrase that looks like an issue but is not | does the second look invent a second issue? |
| clean | 6 | 0, each with a lure | does anything get flagged? |

The domains (28 of them, from rail signalling to dialysis machines) do not overlap any existing set or the prompt examples.
The annotator's own check found no borderline items. The labels still come from a single annotator, so a quick review by
a teammate before the final report would strengthen them. The review should look at the labels without seeing any model output.

## Decision rule (fixed before the live run)

`scripts/run_week12_comparison.py` runs detect_v2 and detect_v3 on the same day on the probe set and the three existing
sets, and promotes v3 only if **all** hold:

| Rule | Condition |
|---|---|
| R1 | on the probe set, v3's F1 is higher than v2's |
| R2 | on the probe set, v3's precision is no more than 0.05 below v2's |
| R3 | on the existing sets, v3 loses no finding that v2 got right |
| R4 | on the existing sets pooled, v3's precision is no more than 0.05 below v2's |
| R5 | *added after the run, see Results:* across all sets, the second look itself adds more correct findings than wrong ones |

It also reports (a) what the second look added inside the v3 run, correct and wrong, which isolates the method from
run-to-run noise, and (b) how many findings differ between v2 and v3's own main pass, which is that noise.

The script prints a verdict; it never changes the default. If the verdict is "promote detect_v3", the change is
`DEFAULT_DETECT_PROMPT = "detect_v3.md"` and `ARCHIVED_DETECT_PROMPTS = ("detect_v1.md", "detect_v2.md")` in
`specflow_detect/constants.py`, then `python scripts/freeze.py --write --note "..."`, then the row in
`docs/prompt_versions.md`.

## How to run it (Windows PC, PowerShell, from `detection\`)

```
python scripts/run_week12_comparison.py --client anthropic --db-dir $env:TEMP\specflow_w12
```

About 50 calls. In PowerShell the temp folder is `$env:TEMP`; `%TEMP%` is cmd.exe syntax, and PowerShell passes it through literally (the first run created a folder named `%TEMP%` inside `detection`, which can be deleted). The key and workspace ID come from `detection\.env` as in Week 11. Outputs go to
`results/evidence_week12/anthropic/`, with `comparison.json` holding everything above.

## Tests

`tests/test_week12.py` (22 test cases; the full suite is now 231 passed, 1 skipped) checks:

- v3's main pass is exactly v2;
- the second-look examples pass the validator and follow their own rules;
- no evaluation-set phrase that is not already in the definitions document appears in the second-look prompt;
- only flagged requirements are sent, with the right open types, and requirement text cannot break the message tags;
- new findings are added and labelled, while repeats, overlaps, extra same-type findings, low-confidence and ungrounded findings are dropped;
- a failed second look leaves the main findings intact;
- the probe set has the stated shape;
- the comparison script counts both / one / none correctly.

## Results (live, claude-sonnet-5-5, 15 Nov 2026, v2 and v3 the same evening, 49 calls, no errors)

| Set | detect_v2 TP / FP / FN | detect_v3 TP / FP / FN | What the second look added |
|---|---|---|---|
| Probe set (blind, 40 labels) | 38 / 0 / 2 | 39 / 0 / 1 | nothing |
| Adversarial | 12 / 0 / 1 | 12 / 0 / 1 | nothing |
| Simulated group set | 18 / 1 / 0 | 18 / 2 / 0 | nothing |
| Student B draft | 12 / 0 / 0 | 12 / 0 / 0 | nothing |
| **All four pooled** | P 0.99 (0.96–1.00), R 0.96 (0.91–1.00) | P 0.98 (0.94–1.00), R 0.98 (0.94–1.00) | 0 of 49 requirements |

**The second look did not work, and the rule as first written would have promoted it anyway.** It was sent 49
requirements in 7 extra calls (21 → 28 calls, +33%) and proposed only three findings, all below the 0.70 floor:

| Requirement | Proposed | Confidence | Against the gold labels |
|---|---|---|---|
| AD12 | ambiguous, "it shall retry" | 0.60 | correct |
| PR01 | untestable, "deliver specimen carriers gently" | 0.60 | wrong (the lure: "gently" is defined as ≤ 2 g) |
| CHA05 | ambiguous, "Receipts shall be sent to the driver" | 0.50 | wrong |

So nothing was added. Every difference between v2 and v3 came from the main pass, which is the same prompt in both:
v3's main pass happened to find PR02 (raising probe-set F1) and happened to bring back G21's false positive. R1 to R4
all passed on that noise. R5 was added after the run, so the verdict depends on what the method did. It fails (0 correct,
0 wrong), and the verdict is **keep detect_v2**. The floor was not lowered after seeing these results. At 0.60 it would
have added one correct finding and one wrong one, which is no evidence either way.

**What the blind set shows about v2 is the more useful result.**

1. The Week 10 error class was overstated. On 16 fresh two-issue requirements, v2 found both issues in 15. The "dropped
   second issue" seen on AD12 and G27 is not a general pattern, and today v2 found G27.
2. Every requirement v2 missed today has the same construction: **"…, and it shall <verb> …" where "it" could be either
   of two components named earlier** (AD12 "it shall retry", PR02 "it shall log", PR04 "it shall announce"). That is a
   narrow, nameable gap, a pronoun antecedent across a clause boundary, and a better target than "stacked requirements".
3. No clean or lure requirement in the probe set was flagged by either prompt (0 false positives in 14 controls).
4. False positives move between runs. G08 and G21, both removed by v2 in Week 11, reappeared in one of today's two
   runs each. Precision differences of one or two findings between single runs are within run-to-run variation.

**Lessons for the method.** A promotion rule must check that the gain comes from the change being tested, not just that
the end-to-end numbers moved. When the main pass is shared, the second stage's own contribution is the test. The probe set
has now been seen, so a future fix aimed at the pronoun gap needs another set written blind to it.

## Final report text (draft, Student C, Week 12)

> **Week 12: a second-look stage, measured on a blind set and not adopted.** Week 10's error analysis suggested that the
> detector reports one issue per requirement and drops the second. Since a Week 11 instruction did not fix this,
> detect_v3 added a method change: requirements that already had a finding were sent once more, asking only for issue
> types not yet reported. To avoid grading the fix on the data that inspired it, a 30-requirement probe set (16 two-issue
> requirements, 8 one-issue requirements with a misleading phrase, 6 clean ones) was written by an independent annotator
> after v3 was frozen, and the promotion rule was written down before the run. Run live on 15 November, the second look
> added no finding on any set: its three proposals were all below the confidence floor, and only one of them was correct.
> The small end-to-end gain came from run-to-run variation in the shared main pass, so v3 was not adopted and detect_v2
> remains the default. The blind set was more informative than the fix. v2 found both issues in 15 of 16 two-issue
> requirements, made no false positive on any control requirement (pooled precision 0.99, recall 0.96 over 83 labels
> on four sets), and every remaining miss was the same pattern: a pronoun ("it shall …") that could refer to either of two
> components. That narrower gap, and the lesson that a promotion rule must attribute the gain to the change, carry into
> any further work.
