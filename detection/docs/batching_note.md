# Batching note - decision record (Week 4)

**Owner:** Amyn Jiwani &nbsp;|&nbsp; **Status:** decision proposed, confirm after the batch-size experiment in section 4 &nbsp;|&nbsp; **Code:** `specflow_detect/batching.py`, `specflow_detect/pipeline.py`

## 1. Decision

| Pass | What is in one call | Default | Allowed by milestone |
|---|---|---|---|
| **1. single** (ambiguous, missing_measure, untestable) | N requirements in document order | **N = 8** | 5-10 |
| **2. pair** (duplicate_meaning, potential_conflict) | M candidate pairs, each with **both** requirement texts | **M = 6** | n/a (a pair costs about two requirements) |

Both defaults are CLI flags (`--batch-size`, `--pair-batch-size`) and fields of `DetectConfig`, so changing them is one line.

Additional rules built into the batch builder:

- A batch also closes at **12 000 characters** of requirement text, whichever limit is hit first.
- A requirement (or pair) of **4 000 characters or more is sent alone and is never truncated**. Truncating would break the verbatim-quote check that grounds every finding.
- Order is preserved; nothing is dropped or reordered, so results are easy to diff against the input.
- Empty, heading-only and invalid records are removed **before** batching (no tokens spent on them).

## 2. Why two passes instead of one

Duplicate and conflict judgements need **both** texts of a pair in front of the model, and Khalid Kanaan's candidate pairs usually link requirements that sit far apart in the document. Putting pairs into the same batches as the single-requirement checks would either split pairs across calls or force the model to scan the whole set. Two passes keep the rule "the LLM only confirms pairs it is given; it never scans for them" structurally true:

1. Pass 1 sees requirements only, and the validator rejects any duplicate/conflict type there (`issue_type_not_allowed_in_mode`).
2. Pass 2 sees only the candidate pairs, and the validator rejects any pair that is not in that batch's candidate list (`pair_not_in_candidates`).

## 3. Why N = 8 (reasoning to check against the experiment)

- **Fixed cost dominates.** The system prompt (rules + four few-shot examples) is about **8 200 characters, roughly 2 000 tokens**. The Week 3 requirements average **84 characters** (about 21 tokens each plus ~11 tokens of tag overhead). With N = 8 the user message is only about 260 tokens, so about 89 % of every call's input is the prompt. Larger batches amortise that fixed cost; N = 1 would pay it 19 times for 19 requirements.
- **Latency and blast radius.** One failed or malformed call affects at most N requirements and is retried (section 5). At N = 10 a failure costs more retries and one slow call delays more results.
- **Output size.** Each requirement returns an entry plus up to three findings (~25-40 tokens per finding). Eight requirements stay comfortably inside the 4 096-token output limit, which also leaves room for the stacked-issue cases.
- **Attention quality.** Very large batches risk the model skimming individual requirements. The 5-10 range in the milestone is conservative; 8 sits in the upper-middle.

These figures are estimates from character counts (about 4 characters per token). The real token counts are in `results/call_log.jsonl` (`input_tokens`, `output_tokens` per call) and should replace the estimates here.

## 4. Experiment to confirm the choice (fill in after running)

Run the same Week 3 set at three batch sizes and compare:

```bash
for n in 5 8 10; do
  python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client anthropic \
    --batch-size $n --out results/batch_$n.json --call-log results/call_log_batch_$n.jsonl \
    --db output/batch_$n.db --findings-json output/batch_$n.json
  python scripts/evaluate_run.py --run results/batch_$n.json --out results/batch_${n}_eval.csv
done
```

| Batch size | Calls (pass 1) | Input tokens | Output tokens | Mean latency / call | Precision | Recall | Ungrounded-evidence rate |
|---|---|---|---|---|---|---|---|
| 5 | ___ | ___ | ___ | ___ | ___ | ___ | ___ |
| 8 | ___ | ___ | ___ | ___ | ___ | ___ | ___ |
| 10 | ___ | ___ | ___ | ___ | ___ | ___ | ___ |

**Chosen size:** ___ **Reason (cost / latency / quality):** ______________________________

With only 19 requirements the precision/recall differences will be within noise; treat the table as a sanity check and re-run it on the larger Week 6 dataset before freezing the value in Week 11.

## 5. Keyed results, retries and failure handling

- Results are **keyed by requirement id** (pass 1) or by **unordered pair** (pass 2), never by position. Any returned id outside the batch is rejected (`id_not_in_batch`); a repeated entry is rejected (`duplicate_entry`).
- Requirements/pairs the model **failed to return**, or that were in a call that errored, are retried (default: 1 retry, `DetectConfig.max_attempts = 2`) with **only the missing ones** resent.
- If the output is **cut off** (`stop_reason = max_tokens`) it is not trusted at all; the missing units are split in half and retried.
- After the last attempt, units still without a valid result are stored with check status `error` and the reason, so the UI can show them instead of silently showing "no issues".
- Every call, including retries, is appended to `results/call_log.jsonl` with its input, raw output, latency, token counts, `stop_reason`, accepted/rejected counts and the prompt version.

## 6. Input formats confirmed with the other modules

| From | Format | Confirmed with | Date |
|---|---|---|---|
| Ali Aljasim (extraction) | `requirement_id, text, source_doc, version, page_section, char_start, char_end` (only the first two are required by detection) | Ali Aljasim | ________ |
| Khalid Kanaan (candidates) | `id_a, id_b, similarity, suspected_type` (`duplicate` / `conflict` / `unknown`) | Khalid Kanaan | ________ |
| Ahmed Kanaan (UI) | `schemas/finding.schema.json` + `checks`, see `docs/schema_contract.md` | Ahmed Kanaan | ________ |

Open questions to settle with the other students:

1. **Ali Aljasim:** will `requirement_id` ever contain whitespace, quotes, `<`, `>` or `&`? (Detection rejects such ids because they are placed in prompt tags.)
2. **Khalid Kanaan:** are pairs emitted once per unordered pair, and is `similarity` already in [0, 1]? (Detection de-duplicates `(a,b)`/`(b,a)` either way.)
3. **Ahmed Kanaan:** is the SQLite file or the JSON export the preferred read path for the UI?
