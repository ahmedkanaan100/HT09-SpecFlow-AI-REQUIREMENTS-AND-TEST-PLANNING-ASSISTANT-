# Edited requirements across versions: the Student A to Student C handoff

**Status:** drafted by Student C (Amyn Jiwani) on 15 Nov 2026 while Student A (Ali Ali Aljasim) was unavailable,
for Ali to review. Nothing under `extraction/` was changed.

## The agreed contract, now tested end to end

1. Ali's extractor gives each requirement a content-hash ID, so on its own an edit reads as *removed + added*.
2. `specflow_extract.version_diff` matches v1 to v2 by text and carries the old ID onto the edited requirement
   (`--records-out`, or `diff_versions(...).records`).
3. Those records go straight into detection's incremental revision (`run_revision`, `--revision`, or the UI
   checkbox). Detection compares by ID and text, so the edit arrives as `modified`. Reviewed findings and tests
   follow it, and are flagged for re-review rather than orphaned.

`detection/tests/test_revision_handoff.py` runs that chain on the pair below. Detection's classification matches
Ali's for every requirement, and only the 8 modified or added requirements go back to the model. The accepted
ambiguity on the faults requirement keeps its status and is flagged `evidence_no_longer_in_text`. The approved test
on idle fees is flagged `requirement_modified`, and the moved requirement's approved test is untouched.

## The revised pair: `charging_srs/` (v1.2 to v1.3)

v1.3 is the author's response to review, which is how most edits arrive. Answer key: `expected.json`, in the format
of `extraction/tests/fixtures/versions/*/expected.json`.

| Change | Count | Examples |
|---|---|---|
| Unchanged | 7 | sessions, overstay alert, idle status report, tokens, RFID lockout |
| Unchanged, moved | 1 | operator-account lockout moved to a new section 6 |
| Modified | 5 | `promptly` to `within 60 seconds`; 15 to 30 minutes; referent named; a clause added; display rewritten as measurable |
| Added | 3 | pre-paid credit; RFID unlock; idle heartbeat (a near-copy of an unchanged requirement) |
| Removed | 1 | charging-time status report withdrawn |

## Result: 14/20 = 70%, and where the misses are

```
python -m specflow_extract.version_diff ../data/eval_set/revisions/charging_srs/charging_srs_v1.txt \
    ../data/eval_set/revisions/charging_srs/charging_srs_v2.txt \
    --expect ../data/eval_set/revisions/charging_srs/expected.json
```

- **False pairing:** the withdrawn charging-time report is matched to the new, unrelated idle heartbeat as one
  `modified` requirement, at similarity 0.76. The tool marks it **low confidence**.
- **Heavy rewording:** the display requirement, rewritten from "easy to read" to luminance and contrast figures,
  reads as removed + added. It is the same requirement, so the key says `modified`.
- **Every true edit was found.** The two errors sit on a low-confidence row and an unmatched pair.

## Suggestions for Ali (not implemented)

- **Pass `low_confidence` through to the reviewer.** It is in the handoff JSON, but detection does not use it.
  Showing "matched with low confidence" on those rows would surface the one false pairing.
- **Revisit the 0.85 match threshold.** Three of the five true modifications here scored 0.69–0.84 and were marked
  low confidence even though they were correct. A threshold tuned on the three existing pairs may be strict for
  edits that fix review findings.
- **A wording change in the condition should block a match.** The false pairing changed "While charging" to
  "When idle". A different leading condition is a strong sign of a different requirement (Defining Terms,
  potential_conflict non-example 2).
