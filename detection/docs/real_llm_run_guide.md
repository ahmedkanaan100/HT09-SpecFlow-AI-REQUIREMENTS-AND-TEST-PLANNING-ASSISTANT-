# Running SpecFlow detection with the real LLM: step by step

**Who:** Student C &nbsp;|&nbsp; **Time:** about 30 minutes the first time &nbsp;|&nbsp; **Produces:** the numbers that replace every `[fill in]` in MCR I and MCR II

Every command below runs from the `detection/` folder. Until now everything was run with `--client mock`, which uses keyword rules and templates, not an LLM. Mock numbers are never reportable. The only change for a real run is `--client anthropic` plus an API key.

---

## Step 0: One-time setup

```bash
cd detection
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest                                # should print "... passed"; no API key is needed for this
```

If `pytest` fails here, fix that first. A real run will not behave better than the tests.

## Step 1: Get an API key

1. Sign in to the Claude Console at https://platform.claude.com.
2. Add billing or credits to the organization. API calls are billed per token, separately from a Claude.ai subscription.
3. Under **API keys**, create a key named `specflow-capstone`. Copy it now; it is shown only once.
4. **Never commit the key.** `.env` is already in `.gitignore`. Do not paste the key into code, the report, or chat.

## Step 2: Put the key in your shell

The code reads environment variables. It does **not** read a `.env` file by itself.

```bash
# macOS / Linux (current terminal only)
export ANTHROPIC_API_KEY="sk-ant-..."
export SPECFLOW_MODEL="claude-sonnet-5-5"     # optional; this is already the default in constants.py
export SPECFLOW_TEMPERATURE="0"               # optional; 0 = most repeatable output

# Windows PowerShell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
$env:SPECFLOW_MODEL = "claude-sonnet-5-5"
```

Model IDs change over time. Check the current list at https://platform.claude.com/docs/en/models/overview. Use the same model for every run you report, and write its ID in the MCR.

## Step 3: Check the inputs (free, no tokens)

```bash
python scripts/validate_inputs.py --requirements stubs/extraction_output_stub.json --pairs stubs/candidate_pairs_stub.json
```

You should see `OK - inputs match the agreed formats`. Run the same command on any extraction JSON or pairs file you get from Ali or Khalid before using it (Step 6).

## Step 4: First real run, Week 4 numbers on the Week 3 set (small, about 4 calls)

```bash
python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client anthropic \
    --out results/week4_run1.json
python scripts/evaluate_run.py --run results/week4_run1.json --out results/week4_eval.csv
```

**What happens behind the scenes:**

1. The 19 requirements are pre-checked. Empty or heading-only text is skipped without a call.
2. They are sent in batches of 8, so there are 3 single-requirement calls. The 3 candidate pairs go in 1 pair call.
3. Each call uses the default detection prompt (`prompts/detect_v2.md` since 15 Nov 2026; earlier runs used `detect_v1.md`) as the system prompt and forces the model to answer through the `report_findings` tool.
4. The validator checks every finding: the quote must be verbatim, the type must be in the closed list, and the pair must be in the candidate list. Anything that fails is rejected and counted. It is never shown.
5. Accepted findings go to `output/specflow_findings.db`. Every call is appended to `results/call_log.jsonl` with its input, output, latency and token counts.

**Read the result.** `evaluate_run.py` prints `overall: precision=… recall=… f1=…`, a line per issue type, and the ungrounded-evidence rate. These are the MCR I `[fill in]` values:

| MCR I slot | Where it comes from |
|---|---|
| Model | `SPECFLOW_MODEL`, also `"model"` in `results/week4_run1.json` |
| Temperature | `SPECFLOW_TEMPERATURE` (0 if you didn't set it) |
| Precision / recall | the `overall:` line, or `overall` in `results/week4_eval_summary.json` |
| Rows | `n_gold_rows` in the summary (15) |

Open `results/week4_eval.csv` to see every true positive, false positive and false negative next to your Week 3 notes. That is where the error patterns for the report come from, for example "over-flags should statements".

## Step 5: If something goes wrong

| Message | Meaning | Fix |
|---|---|---|
| `AuthenticationError` / 401 | key missing or wrong | re-run Step 2 in *this* terminal; `echo $ANTHROPIC_API_KEY` |
| `NotFoundError` / 404 on the model | model ID not available to your account | set `SPECFLOW_MODEL` to an ID from the models page |
| 400 mentioning `temperature` | that model rejects the parameter | `export SPECFLOW_TEMPERATURE=none` |
| 401 `invalid x-api-key` | the key text is wrong (e.g. a stray character when pasting) | check the key starts with `sk-ant-` |
| 400 `must include the anthropic-workspace-id header` | the key is not scoped to one workspace | set `ANTHROPIC_WORKSPACE_ID=wrkspc_...` |
| 401 with a plain-text body `Unauthorized` (not Anthropic's JSON error) | a proxy or sandbox between you and the API is rejecting requests that carry a key; Anthropic never saw it | run from a normal terminal on your own machine |
| 400 `tool_choice ... not supported for this model` | the model rejects forced tool use | handled automatically (falls back to `auto`); or set `SPECFLOW_TOOL_CHOICE=auto` |
| `RateLimitError` / 429 | too many requests | the SDK already retries 3 times; wait a minute and re-run |
| Requirements show status `error` | no valid answer after the retry | read that call's `error` field in `results/call_log.jsonl` |

Newer Console keys can start `sk-ant-usr-` (personal keys) or `sk-ant-svc-` (service accounts) as well as `sk-ant-api03-`. A personal key is often not scoped to a workspace, so set `ANTHROPIC_WORKSPACE_ID` (Console → Settings → Workspaces, the `wrkspc_...` ID) or the first call fails with the 400 above. (Added 15 Nov 2026, after the Week 11 run.)

Re-running is safe. Finding IDs are deterministic, and reviewer decisions are never overwritten.

## Step 6: Week 6 batch run on the larger shared set (detection + test generation)

```bash
python scripts/validate_inputs.py --requirements path/to/A_output.json --pairs path/to/B_pairs.json
python scripts/run_pipeline.py --requirements path/to/A_output.json --pairs path/to/B_pairs.json \
    --client anthropic --out results/week6_run.json --tests-out results/week6_testgen.json
```

Leave out `--pairs` to use Khalid's automatic candidate detection, which is built into the pipeline. Pass `--pairs` only for an external pairs file; `--pairs` with an empty list disables pair checks.

To start from a document instead of extraction JSON, use `--document path/to/spec.pdf` (also `.docx`, `.txt`, `.md`). Ali's extractor runs first and its output is saved to `results/extraction.json`.

**Behind the scenes:** detection runs as in Step 4. Then test generation sends batches of 5 requirements, together with their non-rejected findings, to `prompts/testgen_v1.md` using the `propose_test_cases` tool. Each proposed test passes through the "valid test" rules in `docs/test_validity.md`.

**Read the result:**

| MCR II slot | Field |
|---|---|
| Requirements checked / skipped / error | `stats.requirements_*` in `results/week6_run.json` |
| Findings accepted / rejected, ungrounded-evidence rate | `stats.accepted_findings`, `stats.rejected_findings`, `stats.ungrounded_evidence_rate` |
| LLM calls, mean and p95 latency, tokens (detection) | `stats.llm_calls`, `stats.latency_s_mean`, `stats.latency_s_p95`, `stats.input_tokens`, `stats.output_tokens` |
| Tests accepted / rejected, invalid-test rate | `stats.accepted_tests`, `stats.rejected_tests`, `stats.invalid_test_rate` in `results/week6_testgen.json` |
| Main reasons tests were rejected | `stats.rejections_by_reason` in the same file |
| Tests relying on an assumed threshold | `stats.tests_with_assumed_values` |

Precision/recall on the larger set needs that set's labels in the same format as `data/week3_hand_tagged_set.json`. Then run `python scripts/evaluate_run.py --run results/week6_run.json --gold <labels.json> --out results/week6_eval.csv`.

**Cost:** each run prints its input/output token totals. Multiply them by the per-token price for your model on the Anthropic pricing page. Run on 5 to 10 requirements first if you want a cost estimate before a large set.

## Step 7: Week 7 relationship spot-check (manual, about 15 minutes)

```bash
python scripts/spotcheck_pairs.py make --db output/specflow_findings.db --out results/week7_spotcheck.csv
# open the CSV, fill "verdict" with holds / does_not_hold / unsure for every row, add notes
python scripts/spotcheck_pairs.py score --sheet results/week7_spotcheck.csv --out results/week7_spotcheck_summary.json
```

Report `relationship_precision`, plus `flagged_failure_rate` versus `unflagged_failure_rate`. Together these show whether the automated relationship checks pick out the weak claims.

## Step 8: Week 7 revised-document run

After a document changes, Ali's extractor keeps the same ID for every requirement whose text is unchanged. Edited text gets a new ID, so it shows up as one removed plus one added requirement. Run only the changes (incremental mode):

```bash
python scripts/run_pipeline.py --document path/to/spec_v2.pdf --client anthropic --revision
```

It prints `revision: {'unchanged': …, 'modified': …, 'added': …, 'removed': …}` and how many reviewed items were flagged for re-review. Only added and modified requirements cost tokens.

## Step 9: See the real results in the UI

```bash
python scripts/serve_api.py --client anthropic      # then `npm run dev` in ../frontend
```

The header changes from "Live API · mock detection" to "Live API · LLM detection". Upload a `.pdf`, `.docx`, `.txt` or `.md` document (Ali's extractor runs on the server) or an extraction `.json`. For a revised version, tick "Upload as a revision of the current document" to use incremental mode (reviewed items are kept and flagged). Leave it unticked for the default mode (previous version archived, reviews on changed requirements dropped).

## Step 10: Keep the evidence

Commit `results/week4_run1.json`, `results/week4_eval.csv`, `results/week4_eval_summary.json`, `results/week6_run.json`, `results/week6_testgen.json`, `results/week7_spotcheck*.{csv,json}` and `results/call_log.jsonl`. Do not commit `output/` (the database) or any file containing the key.
