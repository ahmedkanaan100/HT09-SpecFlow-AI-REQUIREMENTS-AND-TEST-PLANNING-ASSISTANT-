# End-to-end trace: T15

> **MOCK RUN - NOT AN LLM RESULT.** This trace was produced with the offline keyword heuristic (`model = mock-heuristic`). Re-run with `--client anthropic` before using it as evidence.

- run_id: `run-20261006T202908Z`   model: `mock-heuristic`   prompt: `detect_v1` (sha256 `2df2d5c50dd0`)
- input: `data/week3_hand_tagged_set.json`

## 1. Input from Ali Aljasim (extraction output)
```json
{
  "requirement_id": "T15",
  "text": "The gateway shall forward alarm events to the appropriate server in a timely manner.",
  "source_doc": "week3_personal_set.txt",
  "version": "v1",
  "page_section": "n/a",
  "char_start": 1202,
  "char_end": 1286
}
```

## 2. Pre-check
Status: `checked` 

## 3. Batch sent to the model
Batch `run-20261006T202908Z-S002` (attempt 1), requirements in this call: T09, T10, T11, T12, T13, T14, T15, T16

User message (the system prompt is the versioned file `prompts/detect_v1.md`):
```xml
<task mode="single">
Assess each requirement below for ambiguous, missing_measure and untestable issues only. Call report_findings once with exactly one entry per requirement id (use an empty findings array when there is nothing to report).
</task>
<requirements>
<requirement id="T09">
The system shall support a large number of concurrent operator sessions.
</requirement>
<requirement id="T10">
The HVAC controller shall resume normal operation after a power loss within a reasonable amount of time.
</requirement>
<requirement id="T11">
The operator dashboard shall be user-friendly and intuitive.
</requirement>
<requirement id="T12">
The system shall be robust against all possible failures.
</requirement>
<requirement id="T13">
The system shall provide the best possible security for occupant data.
</requirement>
<requirement id="T14">
The system shall provide an easy-to-use interface and respond quickly to operator commands.
</requirement>
<requirement id="T15">
The gateway shall forward alarm events to the appropriate server in a timely manner.
</requirement>
<requirement id="T16">
The system shall retain access-event logs for 365 days.
</requirement>
</requirements>
```

## 4. Raw model output for this requirement (forced tool call `report_findings`)
```json
{
  "requirement_id": "T15",
  "related_requirement_id": null,
  "findings": [
    {
      "issue_type": "ambiguous",
      "evidence_quote": "appropriate",
      "confidence": 0.7,
      "explanation": "Mock heuristic matched the phrase 'appropriate' (keyword rule, not an LLM judgement)."
    },
    {
      "issue_type": "missing_measure",
      "evidence_quote": "timely manner",
      "confidence": 0.7,
      "explanation": "Mock heuristic matched the phrase 'timely manner' (keyword rule, not an LLM judgement)."
    }
  ]
}
```

Call stats: latency 0.0002 s, input tokens 296, output tokens 320, stop_reason `tool_use`. Full record in `results/call_log.jsonl`.

## 5. Validator verdict
Accepted findings: 2   Rejected: 0

## 6. Stored finding(s) - exactly what Ahmed Kanaan's UI reads
```json
[
  {
    "finding_id": "F-T15-ambiguous",
    "requirement_id": "T15",
    "issue_type": "ambiguous",
    "evidence_quote": "appropriate",
    "evidence_char_start": 46,
    "evidence_char_end": 57,
    "confidence": 0.7,
    "explanation": "Mock heuristic matched the phrase 'appropriate' (keyword rule, not an LLM judgement).",
    "related_requirement_id": null,
    "status": "pending",
    "prompt_version": "detect_v1",
    "model": "mock-heuristic",
    "created_at": "2026-10-06T20:29:08Z"
  },
  {
    "finding_id": "F-T15-missing_measure",
    "requirement_id": "T15",
    "issue_type": "missing_measure",
    "evidence_quote": "timely manner",
    "evidence_char_start": 70,
    "evidence_char_end": 83,
    "confidence": 0.7,
    "explanation": "Mock heuristic matched the phrase 'timely manner' (keyword rule, not an LLM judgement).",
    "related_requirement_id": null,
    "status": "pending",
    "prompt_version": "detect_v1",
    "model": "mock-heuristic",
    "created_at": "2026-10-06T20:29:08Z"
  }
]
```

## 7. Storage locations
- SQLite (source of truth): `output/demo.db`  tables `findings`, `checks`
- JSON export for flat-file readers: `output/demo_findings.json`

## 8. Schema mismatches found
Every stored finding is validated against `schemas/finding.schema.json` before it is written (validator step); the run produced the stats below. **Add any mismatches reported by Ali Aljasim or D here; none recorded by the code.**
```json
{
  "raw_findings": 15,
  "accepted_findings": 15,
  "rejected_findings": 0,
  "ungrounded_evidence_rate": 0.0,
  "llm_calls": 4
}
```
