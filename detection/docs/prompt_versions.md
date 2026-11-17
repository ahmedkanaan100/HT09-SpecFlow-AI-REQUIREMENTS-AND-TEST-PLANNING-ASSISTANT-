# Detection prompt versions

| Prompt | Status | Since | Why |
|---|---|---|---|
| `prompts/detect_v2.md` | **default** | 2026-11-15 | Week 11 live comparison (below) |
| `prompts/detect_v1.md` | archived | 2026-11-15 | superseded by v2; kept frozen to reproduce MCR I–III and the Week 11 baseline |
| `prompts/detect_v3.md` (+ `second_look_v1.md`) | not adopted | 2026-11-15 | Week 12 live run: the second look added no finding on any set; gain was run-to-run noise (`docs/week12_detect_v3.md`). Kept frozen for reproducibility. |

**Archived** means: the file stays where it is, unchanged and hash-checked by `FREEZE.json`, and can still be run by
name (`run_detection.py --prompt detect_v1.md`, which prints a notice). It is never the default. Archived prompts are
not moved or deleted, because every saved run records `prompt_version` and must stay reproducible.

## Evidence for the switch (live, claude-sonnet-5-5, 15 Nov 2026, v1 re-run the same day)

Source: `results/evidence_week11/anthropic/comparison.json`.

| | detect_v1 | detect_v2 |
|---|---|---|
| Held-out precision (95% CI) | 0.88 (0.76–0.97) | 0.97 (0.89–1.00) |
| Held-out recall (95% CI) | 0.94 (0.84–1.00) | 0.94 (0.84–1.00) |
| Held-out TP / FP / FN | 29 / 4 / 2 | 29 / 1 / 2 |
| Student B draft set P / R (written after v2) | 0.86 / 1.00 | 1.00 / 1.00 |
| Unsupported claims | 0 | 0 |

v2 removed five false positives (AD17, G08, G21, CHA12, OPE04), added none and lost no correct finding. It did
**not** fix the dropped second issue in stacked requirements (AD12, G27 missed by both). The intervals overlap,
so the direction is established and the size is not.

## Rule for the next version

A new prompt is a new file (`detect_v3.md`) plus `scripts/freeze.py --write --note "..."` agreed by the group.
It becomes the default only if, run on the same day as the current default, it loses no correct finding on the
existing sets **and** improves on a set that neither prompt was written against.
