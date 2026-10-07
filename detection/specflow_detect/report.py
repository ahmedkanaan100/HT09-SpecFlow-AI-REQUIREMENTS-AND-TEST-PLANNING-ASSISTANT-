"""Writes results/week5_e2e_run.md: one requirement traced through every stage of the chain."""
from __future__ import annotations

import json
from pathlib import Path


def _fence(s: str, lang: str = "") -> str:
    return f"```{lang}\n{s}\n```"


def write_e2e_trace(run: dict, requirement_id: str, requirements: list[dict], path: str | Path, db_path: str = "", json_path: str = "") -> Path:
    rec = next((r for r in requirements if r.get("requirement_id") == requirement_id), None)
    if rec is None:
        raise ValueError(f"requirement {requirement_id!r} not found in the input")
    check = next((c for c in run["checks"] if c["check_key"] == requirement_id), None)
    call = next((c for c in run["calls"] if c["mode"] == "single" and requirement_id in c["units"]), None)
    entry = None
    if call and isinstance(call.get("output"), dict):
        entry = next((e for e in call["output"].get("results", []) if isinstance(e, dict) and e.get("requirement_id") == requirement_id), None)
    findings = [f for f in run["findings"] if f["requirement_id"] == requirement_id or f.get("related_requirement_id") == requirement_id]
    rejected = [r for r in run["rejected"] if r.get("requirement_id") == requirement_id]

    lines = [f"# End-to-end trace: {requirement_id}", ""]
    if run.get("is_mock"):
        lines += [
            "> **MOCK RUN - NOT AN LLM RESULT.** This trace was produced with the offline keyword heuristic "
            "(`model = mock-heuristic`). Re-run with `--client anthropic` before using it as evidence.",
            "",
        ]
    lines += [
        f"- run_id: `{run['run_id']}`   model: `{run['model']}`   prompt: `{run['prompt_version']}` (sha256 `{run['prompt_sha256']}`)",
        f"- input: `{run['input']}`",
        "",
        "## 1. Input from Ali Aljasim (extraction output)",
        _fence(json.dumps(rec, indent=2, ensure_ascii=False), "json"),
        "",
        "## 2. Pre-check",
        f"Status: `{check['status'] if check else 'n/a'}` {('- ' + check['detail']) if check and check.get('detail') else ''}",
        "",
    ]
    if call:
        lines += [
            "## 3. Batch sent to the model",
            f"Batch `{call['batch_id']}` (attempt {call['attempt']}), requirements in this call: {', '.join(call['units'])}",
            "",
            "User message (the system prompt is the versioned file `prompts/" + run["prompt_version"] + ".md`):",
            _fence(call["input"], "xml"),
            "",
            "## 4. Raw model output for this requirement (forced tool call `report_findings`)",
            _fence(json.dumps(entry, indent=2, ensure_ascii=False) if entry else "(model returned no entry for this requirement)", "json"),
            "",
            f"Call stats: latency {call['latency_s']} s, input tokens {call['input_tokens']}, output tokens {call['output_tokens']}, stop_reason `{call['stop_reason']}`. Full record in `results/call_log.jsonl`.",
            "",
        ]
    lines += ["## 5. Validator verdict", f"Accepted findings: {len(findings)}   Rejected: {len(rejected)}"]
    for r in rejected:
        lines.append(f"- REJECTED `{r['reason']}`: {r['detail']}")
    lines += [
        "",
        "## 6. Stored finding(s) - exactly what Ahmed Kanaan's UI reads",
        _fence(json.dumps(findings, indent=2, ensure_ascii=False), "json") if findings else "No findings: the check row is stored with `findings_count = 0`, so the UI can show 'checked - no issues found'.",
        "",
        "## 7. Storage locations",
        f"- SQLite (source of truth): `{db_path or 'n/a'}`  tables `findings`, `checks`",
        f"- JSON export for flat-file readers: `{json_path or 'n/a'}`",
        "",
        "## 8. Schema mismatches found",
        "Every stored finding is validated against `schemas/finding.schema.json` before it is written (validator step); "
        "the run produced the stats below. **Add any mismatches reported by Ali Aljasim or D here; none recorded by the code.**",
        _fence(json.dumps({k: run["stats"][k] for k in ("raw_findings", "accepted_findings", "rejected_findings", "ungrounded_evidence_rate", "llm_calls")}, indent=2), "json"),
        "",
    ]
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
