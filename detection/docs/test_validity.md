# What counts as a "valid" generated test (Week 6)

**Owner:** Amyn Jiwani &nbsp;|&nbsp; **Code:** `specflow_detect/testgen.py` (`validate_test_output`, `quality_problem`) &nbsp;|&nbsp; **Tests:** `tests/test_testgen.py` &nbsp;|&nbsp; **Prompt:** `prompts/testgen_v1.md`

Schema correctness (`schemas/test_case.schema.json`) is necessary but not enough: a schema-valid test can still be "Verify the system works correctly". A proposed test is **stored and shown to the reviewer only if it passes all six rules below**. Anything else is rejected with a stable reason code, logged in the run JSON and call log, and counted in the invalid-test rate.

| # | Rule | Why it matters | Rejection reason |
|---|---|---|---|
| 1 | **Traceable.** `requirement_id` is in the batch; `finding_id` is null or one of *that* requirement's findings. | Ahmed Kanaan's traceability matrix links requirement → finding → test through these ids; a wrong link is worse than no link. | `id_not_in_batch`, `unknown_finding` |
| 2 | **Complete.** Title, at least one step, expected result; preconditions may be empty. | Contract shape. | `malformed_test`, `schema_violation` |
| 3 | **Concrete.** No placeholders (`TBD`, `TODO`, `TBC`, `???`, `...`, `etc.`, `<slot>`), and every step is an action of at least 3 words. | A tester must be able to run it without asking anyone. | `placeholder_text`, `step_too_short` |
| 4 | **Measurable.** The expected result has a number (value, unit, count, tolerance, code) **or** an observable state ("is locked", "returns", "no email is sent", `LOCKED`, a quoted literal), and none of the vague words *quickly, fast, user-friendly, intuitive, appropriate, reasonable, correctly, properly, as expected, acceptable, adequate, sufficient, efficiently, seamless, smoothly*. | A test whose pass/fail is a judgement call just moves the untestable wording into the test. | `vague_expected_result`, `unmeasurable_expected_result` |
| 5 | **Not a copy.** The expected result is not the requirement text repeated. | "The system shall X" is not an oracle. | `expected_result_copies_requirement` |
| 6 | **Unique.** At most one test per (requirement, finding) pair; the first is kept. | Keeps the matrix one-to-one and the reviewer queue short. | `duplicate_test` |

## Coverage rule

- Every finding the reviewer has **not** rejected gets exactly one test (`finding_id` = that finding). Pair findings (duplicate/conflict) belong to the requirement the evidence was quoted from, so each finding is tested once.
- A requirement with no findings gets one test that verifies it directly (`finding_id = null`).
- Missing or invalid tests are retried once (only the requirements that need it). Still missing afterwards: the requirement's `testgen_checks` row is `partial` (some tests) or `error` (none), so the UI never shows a gap as "covered".

## Assumed values (missing_measure and untestable findings)

A requirement with a missing measure has no threshold to test against. Rather than leaving a placeholder (rule 3), the prompt asks the model to propose a concrete value and mark it **"(assumed threshold - confirm with requirement owner)"** (or "assumed criterion" for untestable wording). The run stats count these as `tests_with_assumed_values` so the reviewer and the MCR can see how many tests depend on an assumption.

## Reviewer decisions are safe

- Ids follow the contract convention `TC-<requirement_id>-<n>`; the number is allocated once per (requirement, finding) key and reused on every re-run.
- Tests with status other than `pending` are never overwritten or pruned. If every expected test of a requirement is already reviewed, the requirement is skipped (`skipped_reviewed`) and no tokens are spent.
- Editing a test in the UI (title, preconditions, steps, expected result) re-checks the schema and sets status `changed`.

## Known limits of the heuristics (to review with real runs)

- Rule 4 is lexical. It can reject a good test phrased unusually ("the operator confirms the alarm") and accept a weak one that happens to contain a number. Every rejection is logged with the offending text, so false rejections can be counted from `results/testgen_run.json` and the list tuned in a new prompt/validator version.
- The rules check that a test is *runnable and measurable*, not that it is the *right* test. Whether it actually verifies the requirement is judged by the reviewer and, in Week 8, by the 1-5 test-quality rubric.

## Metrics reported per run (`stats` in `results/testgen_run.json`)

`accepted_tests`, `rejected_tests`, `invalid_test_rate` (rejected / raw proposals), `rejections_by_reason`, `tests_with_assumed_values`, per-requirement counts for `generated / partial / error / skipped_reviewed`, `llm_calls`, `retries`, latency (total, mean, p95) and input/output tokens. Every call is appended to `results/call_log.jsonl` with `mode: "testgen"`.
