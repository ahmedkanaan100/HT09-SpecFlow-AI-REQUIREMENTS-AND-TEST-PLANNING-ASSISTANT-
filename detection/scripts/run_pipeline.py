#!/usr/bin/env python3
"""Run the whole Amyn Jiwani chain: detection -> test-case generation -> store (what the UI reads).

Examples
  # offline (NO LLM - mock heuristics + template tests), Week 3 set in Ali Aljasim's format:
  python scripts/run_pipeline.py --requirements stubs/extraction_output_stub.json \
      --pairs stubs/candidate_pairs_stub.json --client mock

  # straight from a document (runs Ali Aljasim's extraction first, saves its JSON next to the run):
  python scripts/run_pipeline.py --document ../extraction/samples/door_controller_spec_v1.pdf --client mock

  # real run (Week 6 batch run on a larger set):
  export ANTHROPIC_API_KEY=...
  python scripts/run_pipeline.py --requirements path/to/A_output.json --pairs path/to/B_pairs.json \
      --client anthropic --out results/week6_run.json --tests-out results/week6_testgen.json

  # Week 7: a REVISED version of the document already in --db (same stable IDs from Student A):
  python scripts/run_pipeline.py --requirements path/to/A_output_v2.json --pairs path/to/B_pairs_v2.json \
      --client anthropic --revision

  # regenerate tests only, from the findings already in the store (e.g. after reviewer decisions):
  python scripts/run_pipeline.py --requirements path/to/A_output.json --tests-only --client anthropic
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import json
from pathlib import Path

from specflow_extract import extract_file

from specflow_detect import constants as C
from specflow_detect.evaluation import load_gold, requirement_records
from specflow_detect.llm_client import make_client
from specflow_detect.pipeline import DetectConfig, load_pairs_file, load_requirements_file
from specflow_detect.service import run_full_pipeline, run_revision
from specflow_detect.storage import FindingStore
from specflow_detect.testgen import TestCaseGenerator, TestgenConfig


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--gold", help="hand-tagged set JSON (requirements + stub candidate pairs)")
    src.add_argument("--requirements", help="Ali Aljasim extraction output JSON")
    src.add_argument("--document", help=".pdf/.docx/.txt/.md: run Ali Aljasim's extraction, then the pipeline")
    ap.add_argument("--extraction-out", default="results/extraction.json", help="with --document: extraction JSON")
    ap.add_argument("--pairs", help="Khalid Kanaan candidate pairs JSON")
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    ap.add_argument("--model")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--testgen-batch-size", type=int, default=5)
    ap.add_argument("--no-tests", action="store_true", help="detection only")
    ap.add_argument("--tests-only", action="store_true", help="skip detection; generate tests from findings in --db")
    ap.add_argument("--revision", action="store_true",
                    help="treat the input as a revised version of the document in --db: only added/modified "
                         "requirements are re-run, reviewed items of changed requirements are flagged")
    ap.add_argument("--db", default="output/specflow_findings.db")
    ap.add_argument("--findings-json", default="output/findings.json")
    ap.add_argument("--test-cases-json", default="output/test_cases.json")
    ap.add_argument("--call-log", default="results/call_log.jsonl")
    ap.add_argument("--out", default="results/run.json", help="detection run JSON")
    ap.add_argument("--tests-out", default="results/testgen_run.json", help="test-generation run JSON")
    args = ap.parse_args()

    if args.gold:
        gold = load_gold(args.gold)
        reqs, pairs, label = requirement_records(gold), gold.get("candidate_pairs", []), args.gold
    elif args.document:
        ext = extract_file(args.document)
        Path(args.extraction_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.extraction_out).write_text(json.dumps(ext.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"extraction: {len(ext.records)} requirements from {ext.source_doc} -> {args.extraction_out}")
        reqs, pairs, label = ext.records, None, args.document
    else:
        reqs, pairs, label = load_requirements_file(args.requirements), None, args.requirements
    if args.pairs:
        pairs = load_pairs_file(args.pairs)

    client = make_client(args.client, args.model)
    if client.is_mock:
        print("=" * 78 + "\n MOCK RUN: keyword heuristics + template tests, NO LLM. Not reportable results.\n" + "=" * 78)
    store = FindingStore(args.db)
    tg_cfg = TestgenConfig(batch_size=args.testgen_batch_size)

    if args.tests_only:
        store.replace_requirements(reqs)
        checked = {c["check_key"] for c in store.get_checks() if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
        tg = TestCaseGenerator(client, tg_cfg, store=store, call_log_path=args.call_log).run(reqs, store.get_findings(), checked)
        store.record_run("testgen", {**tg.to_dict(), "input": label})
        tg.write_json(args.tests_out)
        store.export_test_cases_json(args.test_cases_json)
        _print_tg(tg.stats)
        store.close()
        return 0

    if args.revision:
        rv = run_revision(
            reqs, pairs, client, store, detect_config=DetectConfig(batch_size=args.batch_size), testgen_config=tg_cfg,
            call_log_path=args.call_log, input_label=label, generate_tests=not args.no_tests,
            findings_json=args.findings_json, test_cases_json=args.test_cases_json,
        )
        print(f"revision: {rv.diff.counts}  retired {rv.retired}  flagged for re-review {rv.flagged}")
        if rv.detection:
            rv.detection.write_json(args.out)
            print(f"  detection re-ran on {rv.detection.stats['requirements_total']} changed requirement(s), "
                  f"{rv.detection.stats['pairs_checked']} pair(s)")
        if rv.testgen:
            rv.testgen.write_json(args.tests_out)
            _print_tg(rv.testgen.stats)
        store.close()
        return 0

    res = run_full_pipeline(
        reqs, pairs, client, store, detect_config=DetectConfig(batch_size=args.batch_size), testgen_config=tg_cfg,
        call_log_path=args.call_log, input_label=label, generate_tests=not args.no_tests,
        findings_json=args.findings_json, test_cases_json=args.test_cases_json,
    )
    res.detection.write_json(args.out)
    s = res.detection.stats
    print(f"detection {res.detection.run_id}  model={res.detection.model}  prompt={res.detection.prompt_version}")
    print(f"  requirements {s['requirements_checked']}/{s['requirements_total']} checked, pairs {s['pairs_checked']}/{s['pairs_total']}")
    print(f"  findings {s['accepted_findings']} accepted, {s['rejected_findings']} rejected (ungrounded rate {s['ungrounded_evidence_rate']})")
    if res.testgen:
        res.testgen.write_json(args.tests_out)
        _print_tg(res.testgen.stats)
    print(f"wrote {args.db}, {args.findings_json}, {args.test_cases_json}, {args.call_log}")
    store.close()
    return 0


def _print_tg(s: dict) -> None:
    print(f"test generation: {s['accepted_tests']} tests accepted, {s['rejected_tests']} rejected "
          f"(invalid-test rate {s['invalid_test_rate']}), {s['tests_with_assumed_values']} with assumed values")
    print(f"  requirements generated {s['requirements_generated']}, partial {s['requirements_partial']}, "
          f"error {s['requirements_error']}, skipped (already reviewed) {s['requirements_skipped_reviewed']}")
    if s["rejections_by_reason"]:
        print("  rejections by reason:", s["rejections_by_reason"])


if __name__ == "__main__":
    raise SystemExit(main())
