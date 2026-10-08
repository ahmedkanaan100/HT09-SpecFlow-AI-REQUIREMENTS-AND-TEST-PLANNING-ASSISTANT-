# detection/ - Amyn Jiwani module (LLM issue detection + test-case proposal)

Part of **HT09: Specflow**. This module takes requirements from Ali Aljasim's extraction step and Khalid Kanaan's candidate pairs, asks an LLM to flag five kinds of quality issue, **rejects anything it cannot ground in the source text**, proposes a test case for every finding (Week 6), **rejects any test that is not traceable, concrete and measurable**, and serves the results to Ahmed Kanaan's reviewer UI.

```
Ali Aljasim records ─┐                                         ┌─ test generation (testgen_v1, propose_test_cases)
                   ├─> pre-checks -> batches -> LLM -> validator ─┤      -> test validator ("valid test" rules)
Khalid Kanaan pairs  ──┘   (empty/heading)   (report_findings) (grounding)└──────────────┬───────────────────────────
                                                                                     v
                                    SQLite output/specflow_findings.db  (+ output/findings.json, output/test_cases.json)
                                                                                     v
                                    REST API specflow_detect/api.py  <->  Ahmed Kanaan's UI (frontend/)  - reviewer decisions written back
```

Issue types (closed list): `ambiguous`, `missing_measure`, `untestable` (single requirement) and `duplicate_meaning`, `potential_conflict` (candidate pairs only). Definitions: `docs/defining_terms_student_c.md`.

## Quick start

```bash
cd detection
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest                                   # 100+ tests, no API key needed

# 1. Offline plumbing check (keyword heuristics, NO LLM):
python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client mock

# 2. Real Week 4 run on the Week 3 hand-tagged set:
export ANTHROPIC_API_KEY=sk-ant-...      # optional: SPECFLOW_MODEL, SPECFLOW_TEMPERATURE (see .env.example)
python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client anthropic --out results/week4_run1.json
python scripts/evaluate_run.py  --run results/week4_run1.json --out results/week4_eval.csv

# 3. Week 5: real upstream files + a traced requirement for the MCR
python scripts/run_detection.py --requirements <A_output.json> --pairs <B_pairs.json> --client anthropic \
    --out results/week5_run.json --trace <REQ_ID> --trace-out results/week5_e2e_run.md

# 4a. Whole chain straight from a document (runs Ali Aljasim's extraction first):
python scripts/run_pipeline.py --document ../extraction/samples/door_controller_spec_v1.pdf --client anthropic

# 4. Week 6: whole chain (detection + test-case generation) on a larger set
python scripts/run_pipeline.py --requirements <A_output.json> --pairs <B_pairs.json> --client anthropic \
    --out results/week6_run.json --tests-out results/week6_testgen.json

# 5. Serve results to Ahmed Kanaan's UI (then `npm run dev` in ../frontend)
python scripts/serve_api.py --client mock        # or --client anthropic
```

`.venv` is only a local Python environment and is excluded from Git. It is not
required in the repository: after cloning, create a new environment or use an
existing Python environment, then install `requirements.txt`.

The API and the UI integration are described in `docs/api.md`. From the repo root, the UI at http://localhost:3000 reads the API at http://localhost:8000. Upload a `.txt` file, Ali Aljasim's `.json`, or click **Load Sample Set**.

> **Mock runs are not LLM results.** `--client mock` uses keyword rules so everyone can test the pipeline offline. The run JSON, trace and eval CSV are stamped `mock-heuristic` and the scripts print a banner. Never copy mock numbers into the MCR.

## Layout and where each MCR evidence item comes from

| MCR evidence | File | How it is produced |
|---|---|---|
| Finding + test-case schemas | `schemas/finding.schema.json`, `schemas/test_case.schema.json` (+ `schemas/tools/*.tool.json` for the model) | written (this repo) |
| Edge-case tests (6 inputs) | `tests/test_edge_cases.py` | `pytest tests/test_edge_cases.py` |
| Prompt v1 | `prompts/detect_v1.md` | written (this repo) |
| First run on Week 3 set | `results/week4_run1.json` | step 2 above |
| Precision/recall | `results/week4_eval.csv`, `results/week4_eval_summary.json` | `scripts/evaluate_run.py` |
| Batching decision | `docs/batching_note.md` | written; fill the experiment table |
| End-to-end chain + call log | `results/week5_e2e_run.md`, `results/call_log.jsonl` | step 3 above |
| Bad-evidence rejection tests (5) | `tests/test_grounding.py` | `pytest tests/test_grounding.py` |
| Status + reconciliation | `docs/week5_status.md`, `docs/disagreements.md` | templates to fill |
| **Week 6:** test-case generation pipeline | `specflow_detect/testgen.py`, `prompts/testgen_v1.md`, `tests/test_testgen.py` | `scripts/run_pipeline.py` |
| **Week 6:** definition of a "valid" test | `docs/test_validity.md` | written; rules enforced by the test validator |
| **Week 6:** batch run + call logging (detection and testgen) | `results/week6_run.json`, `results/week6_testgen.json`, `results/call_log.jsonl` | step 4 above |
| Integration with Ahmed Kanaan's UI | `specflow_detect/api.py`, `docs/api.md`, `tests/test_api.py` | `scripts/serve_api.py` |
| Week 3: definitions, set, schema sign-off | `docs/defining_terms_student_c.md`, `data/week3_hand_tagged_set.json/.csv`, `docs/schema_contract.md` | written; review the labels yourself |

Other folders: `specflow_detect/` (code), `data/`, `samples/` (a small `.txt` document for UI demos), `results/` (`_mock_demo/` shows file formats only), `output/` (runtime store, git-ignored).

Document uploads (`.pdf`, `.docx`, `.txt`, `.md`) go through Ali Aljasim's real extraction module in `../extraction/` (installed by `requirements.txt` as `-e ../extraction`). `specflow_detect/standins.py` still holds a **temporary stand-in** for Khalid Kanaan's candidate pairs, used only for API uploads so the UI can be demoed end-to-end; it is not part of this module's results.

**Stand-ins so the other modules can build in parallel** (all in `stubs/`, regenerate with `python scripts/prepare_stubs.py` and `python scripts/make_sample_data.py`):

| File | For | Replace with |
|---|---|---|
| `extraction_output_stub.json` | Ali Aljasim's format, Week 3 set (ids `T01`... match the gold labels, so evaluation keeps using it) | Real output: `../extraction/samples/door_controller_spec_v1.requirements.json`, or `--document` below |
| `candidate_pairs_stub.json` | Khalid Kanaan's format (1 conflict, 1 duplicate, 1 decoy) | B's real candidate pairs |
| `sample_findings.json`, `sample_test_cases.json` | Ahmed Kanaan's UI: every issue type, every status, every check state | real `output/findings.json` |

## Design decisions worth knowing for the oral exam

- **Forced tool use + validator.** The model must answer by calling `report_findings`, which constrains the structure; the **validator is the real guarantee**, because a schema does not stop a model from inventing evidence.
- **Verbatim evidence.** A finding is kept only if its quote is a literal substring of its own requirement. Whitespace differences are tolerated; paraphrases and quotes from a neighbouring requirement are rejected. The stored quote is the real slice of the source text.
- **Offsets computed, not generated.** Language models miscount characters, so the model returns only a quote and the validator computes `evidence_char_start/end` (Unicode code points).
- **Two passes.** Single-requirement checks and pair confirmation are separate calls so the LLM can only confirm Khalid Kanaan's candidate pairs, never scan for them.
- **Failures are visible.** Empty/heading/invalid input is skipped before any call; unreturned results are retried; anything still failing is stored as `error` rather than silently shown as "no issues".
- **Reviewer decisions are safe.** Finding ids are deterministic and re-running detection never overwrites a reviewer's `status` (or an explanation the reviewer edited). Test ids (`TC-<req>-<n>`) are allocated once per (requirement, finding) and reviewed tests are never regenerated or overwritten.
- **A test is a claim too.** Generated tests go through their own validator (`docs/test_validity.md`): traceable ids, no placeholders, a measurable expected result, no vague wording. Missing values for `missing_measure` findings are proposed as explicitly marked *assumed* thresholds, never hidden.

## Known limits (honest list)

- The Week 3 set has 19 requirements, so precision/recall are noisy; treat them as a baseline.
- `detect_v1` has not been tuned; expect over-flagging of "should" statements and `missing_measure`/`untestable` confusion.
- The default model id is in `constants.py` / `SPECFLOW_MODEL`; if your account uses another id, set the variable. If a model rejects the `temperature` parameter, set `SPECFLOW_TEMPERATURE=none`.
- `testgen_v1` has not been tuned on real runs yet. The "measurable expected result" check is lexical (see the limits in `docs/test_validity.md`). Review `rejections_by_reason` after the first real run.
- `--client mock` test cases are templates, not LLM proposals. Each one says so in its first precondition.