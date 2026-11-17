#!/usr/bin/env python3
"""Collect the evidence for Student C's compliance reports in short, restartable steps.

Each step makes only a few LLM calls, so it fits in a short session; state lives in SQLite files under
--work. Run the steps in order (or `all`):

  python scripts/collect_evidence.py --client anthropic --step gold-detect   # Week 3 set: detection + precision/recall
  python scripts/collect_evidence.py --client anthropic --step gold-tests    # Week 3 set: test generation
  python scripts/collect_evidence.py --client anthropic --step door          # Ali's door-controller PDF: detection
  python scripts/collect_evidence.py --client anthropic --step door-tests    #   ... test generation
  python scripts/collect_evidence.py --client anthropic --step door-rev      # revised door spec (v2), incremental mode
  python scripts/collect_evidence.py --client anthropic --step srs           # shared sample SRS: detection
  python scripts/collect_evidence.py --client anthropic --step srs-tests     #   ... test generation
  python scripts/collect_evidence.py --step finalize                         # spot-check sheet + evidence_summary.json

The API key is read from the environment or from detection/.env (ANTHROPIC_API_KEY=...). It is never printed.
Results go to --out (default results/evidence): run JSONs, eval CSV, call log, spot-check sheet, summary.
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import json
import os
import sys
from pathlib import Path

from specflow_detect import constants as C
from specflow_detect.evaluation import evaluate, load_gold, requirement_records
from specflow_detect.llm_client import make_client
from specflow_detect.pipeline import Detector, load_pairs_file
from specflow_detect.service import run_revision
from specflow_detect.spotcheck import build_sheet, write_sheet
from specflow_detect.storage import FindingStore
from specflow_detect.testgen import TestCaseGenerator

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent


def load_key() -> None:
    """ANTHROPIC_API_KEY (+ optional ANTHROPIC_WORKSPACE_ID, SPECFLOW_MODEL) from detection/.env unless already set."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        k, v = k.strip(), v.split(" #")[0].strip().strip('"').strip("'")
        if k in ("ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID", "SPECFLOW_MODEL") and v and not os.environ.get(k):
            os.environ[k] = v


def extract(path: Path) -> list[dict]:
    sys.path.insert(0, str(REPO / "extraction"))
    from specflow_extract import extract_bytes
    return extract_bytes(path.read_bytes(), path.name).records


def detect(store, client, reqs, pairs, label, out, name, call_log):
    store.replace_requirements(reqs)
    det = Detector(client, store=store, call_log_path=call_log).run(reqs, pairs, input_label=label)
    store.record_run("detection", det.to_dict())
    det.write_json(out / f"{name}_detection.json")
    return det


def tests(store, client, out, name, call_log, label):
    reqs = store.get_requirements()
    checked = {c["check_key"] for c in store.get_checks() if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
    tg = TestCaseGenerator(client, store=store, call_log_path=call_log).run(reqs, store.get_findings(), checked_ids=checked)
    store.record_run("testgen", {**tg.to_dict(), "input": label})
    tg.write_json(out / f"{name}_testgen.json")
    return tg


def brief(stats: dict, keys) -> str:
    return ", ".join(f"{k}={stats.get(k)}" for k in keys)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--step", required=True,
                    choices=["gold-detect", "gold-tests", "door", "door-tests", "door-rev", "srs", "srs-tests", "finalize", "all"])
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    ap.add_argument("--model")
    ap.add_argument("--work", default="output/evidence")
    ap.add_argument("--out", default="results/evidence")
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    call_log = out / "call_log.jsonl"
    steps = ["gold-detect", "gold-tests", "door", "door-tests", "door-rev", "srs", "srs-tests", "finalize"] if args.step == "all" else [args.step]
    client = None
    if any(s != "finalize" for s in steps):
        load_key()
        if args.client == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
            print("ANTHROPIC_API_KEY not found (environment or detection/.env)")
            return 2
        client = make_client(args.client, args.model)
        print(f"client={args.client} model={client.model}")

    for step in steps:
        if step == "gold-detect":
            gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
            st = FindingStore(work / "gold.db"); st.clear()
            # The gold set's own candidate pairs are used so the evaluation isolates Student C's module.
            det = detect(st, client, requirement_records(gold), gold["candidate_pairs"], "week3_hand_tagged_set", out, "gold", call_log)
            rows, summary = evaluate(det.to_dict(), gold)
            (out / "gold_eval_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
            import csv
            with (out / "gold_eval.csv").open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader(); w.writerows(rows)
            o = summary["overall"]
            print(f"gold-detect: {brief(det.stats, ['requirements_checked', 'pairs_checked', 'accepted_findings', 'rejected_findings', 'ungrounded_evidence_rate', 'llm_calls'])}")
            print(f"  precision={o['precision']} recall={o['recall']} f1={o['f1']} (TP {o['tp']}, FP {o['fp']}, FN {o['fn']})")
            st.close()
        elif step in ("gold-tests", "door-tests", "srs-tests"):
            name = step.split("-")[0]
            st = FindingStore(work / f"{name}.db")
            tg = tests(st, client, out, name, call_log, name)
            print(f"{step}: {brief(tg.stats, ['accepted_tests', 'rejected_tests', 'invalid_test_rate', 'tests_with_assumed_values', 'requirements_generated', 'requirements_partial', 'requirements_error', 'llm_calls'])}")
            if tg.stats["rejections_by_reason"]:
                print("  rejections:", tg.stats["rejections_by_reason"])
            st.close()
        elif step == "door":
            st = FindingStore(work / "door.db"); st.clear()
            reqs = extract(REPO / "extraction/samples/door_controller_spec_v1.pdf")
            det = detect(st, client, reqs, None, "door_controller_spec_v1.pdf", out, "door", call_log)
            print(f"door: {brief(det.stats, ['requirements_total', 'requirements_checked', 'pairs_checked', 'accepted_findings', 'rejected_findings', 'ungrounded_evidence_rate', 'llm_calls'])}")
            st.close()
        elif step == "srs":
            st = FindingStore(work / "srs.db"); st.clear()
            reqs = extract(REPO / "docs/sample_srs.txt")
            det = detect(st, client, reqs, None, "sample_srs.txt", out, "srs", call_log)
            print(f"srs: {brief(det.stats, ['requirements_total', 'requirements_checked', 'pairs_checked', 'accepted_findings', 'rejected_findings', 'ungrounded_evidence_rate', 'llm_calls'])}")
            st.close()
        elif step == "door-rev":
            st = FindingStore(work / "door.db")
            # Simulated reviewer: accept every finding on the requirement that the revision edits.
            texts = {r["requirement_id"]: r["text"] for r in st.get_requirements()}
            accepted = [f["finding_id"] for f in st.get_findings() if "load quickly" in texts.get(f["requirement_id"], "")]
            for fid in accepted:
                st.update_finding(fid, status="accepted")
            reqs = extract(ROOT / "samples/door_controller_spec_v2.txt")
            rv = run_revision(reqs, None, client, st, call_log_path=call_log, input_label="door_controller_spec_v2.txt")
            json.dump({"accepted_before_revision": accepted, "summary": rv.summary(),
                       "trace_flags": st.get_trace_flags(), "changes": st.get_requirement_changes()},
                      (out / "door_revision.json").open("w", encoding="utf-8"), indent=2, ensure_ascii=False)
            print(f"door-rev: {rv.diff.counts}, flagged {rv.flagged}, accepted before revision: {accepted}")
            if rv.detection:
                print(f"  re-analysed {rv.detection.stats['requirements_total']} requirement(s), {rv.detection.stats['pairs_checked']} pair(s)")
            st.close()
        elif step == "finalize":
            finalize(work, out)
    return 0


def finalize(work: Path, out: Path) -> None:
    summary = {"runs": {}, "samples": [], "call_log": {}}
    sheet_rows = []
    for name in ("gold", "door", "srs"):
        db = work / f"{name}.db"
        if not db.exists():
            continue
        st = FindingStore(db)
        reqs = {r["requirement_id"]: r for r in st.get_requirements()}
        # Stats come from the step's own run files (the door store also holds the later revision run).
        det = json.loads((out / f"{name}_detection.json").read_text(encoding="utf-8")) if (out / f"{name}_detection.json").exists() else None
        tg = json.loads((out / f"{name}_testgen.json").read_text(encoding="utf-8")) if (out / f"{name}_testgen.json").exists() else None
        summary["runs"][name] = {"detection": det and {**det["stats"], "model": det["model"], "is_mock": det["is_mock"]},
                                 "testgen": tg and tg["stats"]}
        tests_by_f = {t["finding_id"]: t for t in st.get_test_cases() if t["finding_id"]}
        for f in st.get_findings():
            if f["finding_id"] in tests_by_f and len([s for s in summary["samples"] if s["run"] == name]) < 3:
                summary["samples"].append({"run": name, "requirement": reqs.get(f["requirement_id"], {}).get("text"),
                                           "related": reqs.get(f.get("related_requirement_id") or "", {}).get("text"),
                                           "finding": f, "test_case": tests_by_f[f["finding_id"]]})
        sheet_rows += build_sheet(st.get_findings(), list(reqs.values()), sample_unflagged=50)
        st.close()
    write_sheet(sheet_rows, out / "week7_spotcheck.csv")
    lat, tin, tout, n, err = [], 0, 0, 0, 0
    if (out / "call_log.jsonl").exists():
        for line in (out / "call_log.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            n += 1; lat.append(r["latency_s"]); tin += r["input_tokens"] or 0; tout += r["output_tokens"] or 0
            err += 1 if r.get("error") else 0
    lat.sort()
    summary["call_log"] = {"calls": n, "errors": err, "input_tokens": tin, "output_tokens": tout,
                           "latency_mean_s": round(sum(lat) / n, 2) if n else None,
                           "latency_p95_s": lat[max(0, int(0.95 * n) - 1)] if n else None}
    summary["spotcheck_rows"] = len(sheet_rows)
    summary["spotcheck_flagged"] = sum(1 for r in sheet_rows if r["auto_flags"])
    (out / "evidence_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"finalize: {n} calls ({err} errors), tokens in/out {tin}/{tout}, latency mean {summary['call_log']['latency_mean_s']} s, "
          f"spot-check sheet {len(sheet_rows)} pair finding(s) ({summary['spotcheck_flagged']} flagged)")


if __name__ == "__main__":
    raise SystemExit(main())
