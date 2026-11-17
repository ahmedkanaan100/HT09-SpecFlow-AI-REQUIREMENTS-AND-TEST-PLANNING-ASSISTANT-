#!/usr/bin/env python3
"""Week 8: run the full pipeline against the adversarial set and report the three required rates.

  python scripts/run_adversarial.py --client anthropic --out results/evidence_week9

Metrics (all defined here so the numbers in the compliance report can be checked by hand against the CSV):

  false-positive rate   over-flagging. Measured where the correct answer is "say nothing":
                          requirements - clean requirements that received >=1 finding / clean requirements
                          pairs        - decoy candidate pairs that received a finding / decoy pairs
  false-negative rate   gold labels that no finding matched / gold labels. Reported per family, because a miss
                        in the stacked family means an issue was dropped or merged into another one.
  ungrounded-evidence   findings rejected by the validator for an evidence quote that is not in the
  rate                  requirement, divided by all findings the model proposed. Comes from the run stats.

A finding matches a gold label on (requirement, issue type), or (unordered pair, issue type) for pair findings;
the evidence quote is checked separately by the validator.
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from specflow_detect import constants as C
from specflow_detect.evaluation import evaluate, load_gold, requirement_records
from specflow_detect.llm_client import make_client
from specflow_detect.pipeline import Detector
from specflow_detect.storage import FindingStore
from specflow_detect.testgen import TestCaseGenerator
from specflow_detect.validator import pair_label

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("perfect", "stacked", "near_duplicate_true", "near_duplicate_decoy")


def load_key() -> None:
    """ANTHROPIC_API_KEY (+ optional ANTHROPIC_WORKSPACE_ID, SPECFLOW_MODEL) from detection/.env unless already set."""
    import os
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        k, v = k.strip(), v.split(" #")[0].strip().strip('"').strip("'")
        if k in ("ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID", "SPECFLOW_MODEL") and v and not os.environ.get(k):
            os.environ[k] = v


def family_report(gold: dict, run: dict, rows: list[dict]) -> dict:
    """Per-family counts plus the drop/merge check on the stacked family.

    Sets without a 'family' field (the group evaluation set) get the same over-flagging and stacked checks,
    derived from the labels instead: 'clean' is any requirement with no label that is in no gold pair, and
    'stacked' is any requirement carrying more than one label."""
    fam_of = {r["requirement_id"]: r.get("family") for r in gold["requirements"]}
    has_families = any(fam_of.values())
    gold_pair_units = {pair_label(r["requirement_id"], lab["related_requirement_id"])
                       for r in gold["requirements"] for lab in r["labels"] if lab.get("related_requirement_id")}
    in_gold_pair = {x for unit in gold_pair_units for x in unit.split("~")}
    decoy_pairs = [p for p in gold["candidate_pairs"] if pair_label(p["id_a"], p["id_b"]) not in gold_pair_units]

    out = {}
    if has_families:
        for fam in FAMILIES:
            ids = {rid for rid, f in fam_of.items() if f == fam}
            sub = [r for r in rows if r["requirement_id"] in ids]
            tp = sum(r["outcome"] == "TP" for r in sub)
            fp = sum(r["outcome"] == "FP" for r in sub)
            fn = sum(r["outcome"] == "FN" for r in sub)
            n_gold = sum(len(r["labels"]) for r in gold["requirements"] if r["requirement_id"] in ids)
            out[fam] = {"requirements": len(ids), "gold_labels": n_gold, "tp": tp, "fp": fp, "fn": fn,
                        "false_negative_rate": round(fn / n_gold, 4) if n_gold else None}

    # over-flagging: requirements whose correct answer is "no finding"
    if has_families:
        clean_ids = [r["requirement_id"] for r in gold["requirements"]
                     if fam_of[r["requirement_id"]] in ("perfect", "near_duplicate_decoy")]
    else:
        clean_ids = [r["requirement_id"] for r in gold["requirements"]
                     if not r["labels"] and r["requirement_id"] not in in_gold_pair]
    flagged_clean = sorted({f["requirement_id"] for f in run["findings"] if f["requirement_id"] in clean_ids}
                           | {f["related_requirement_id"] for f in run["findings"]
                              if f.get("related_requirement_id") in clean_ids})
    flagged_decoys = sorted({pair_label(f["requirement_id"], f["related_requirement_id"])
                             for f in run["findings"] if f.get("related_requirement_id")}
                            & {pair_label(p["id_a"], p["id_b"]) for p in decoy_pairs})

    # drop / merge check: one finding per gold label, on the stacked family
    stacked = []
    by_req = defaultdict(list)
    for f in run["findings"]:
        by_req[f["requirement_id"]].append(f["issue_type"])
    for r in gold["requirements"]:
        is_stacked = fam_of[r["requirement_id"]] == "stacked" if has_families else len(r["labels"]) > 1
        if not is_stacked:
            continue
        want = sorted(lab["issue_type"] for lab in r["labels"])
        got = sorted(by_req.get(r["requirement_id"], []))
        stacked.append({"requirement_id": r["requirement_id"], "expected": want, "reported": got,
                        "all_reported": set(want) <= set(got), "extra": sorted(set(got) - set(want))})

    return {
        "by_family": out,
        "over_flagging": {
            "clean_requirements": len(clean_ids),
            "clean_requirements_flagged": flagged_clean,
            "false_positive_rate_requirements": round(len(flagged_clean) / len(clean_ids), 4) if clean_ids else None,
            "decoy_pairs": [pair_label(p["id_a"], p["id_b"]) for p in decoy_pairs],
            "decoy_pairs_flagged": flagged_decoys,
            "false_positive_rate_pairs": round(len(flagged_decoys) / len(decoy_pairs), 4) if decoy_pairs else None,
        },
        "stacked_drop_merge_check": stacked,
        "stacked_all_issues_reported": all(s["all_reported"] for s in stacked),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    ap.add_argument("--model")
    ap.add_argument("--set", default="data/week8_adversarial_set.json")
    ap.add_argument("--name", default="adversarial")
    ap.add_argument("--work", default="output/week9")
    ap.add_argument("--out", default="results/evidence_week9")
    ap.add_argument("--no-tests", action="store_true", help="detection only, skip test generation")
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    call_log = out / "call_log.jsonl"
    load_key()
    client = make_client(args.client, args.model)
    print(f"client={args.client} model={client.model}")

    gold = load_gold(ROOT / args.set)
    reqs = requirement_records(gold)
    store = FindingStore(work / f"{args.name}.db")
    store.clear()
    store.replace_requirements(reqs)

    det = Detector(client, store=store, call_log_path=call_log).run(
        reqs, gold["candidate_pairs"], input_label=Path(args.set).name)
    store.record_run("detection", det.to_dict())
    det.write_json(out / f"{args.name}_detection.json")

    run = det.to_dict()
    rows, summary = evaluate(run, gold)
    summary["caveat"] = ("Adversarial set: built to be hard, so these numbers are a stress test and are NOT comparable "
                         "with scores on an ordinary requirements document.")
    fam = family_report(gold, run, rows)
    summary["adversarial"] = fam

    tg = None
    if not args.no_tests:
        checked = {c["check_key"] for c in store.get_checks()
                   if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
        tg = TestCaseGenerator(client, store=store, call_log_path=call_log).run(
            reqs, store.get_findings(), checked_ids=checked)
        store.record_run("testgen", {**tg.to_dict(), "input": args.name})
        tg.write_json(out / f"{args.name}_testgen.json")
        summary["testgen"] = tg.stats

    with (out / f"{args.name}_eval.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (out / f"{args.name}_eval_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    o = summary["overall"]
    ov = fam["over_flagging"]
    print(f"\n{args.name}: {det.stats['requirements_checked']} requirements, {det.stats['pairs_checked']} pairs, "
          f"{det.stats['accepted_findings']} findings, {det.stats['llm_calls']} calls")
    print(f"  overall      precision={o['precision']} recall={o['recall']} f1={o['f1']} (TP {o['tp']}, FP {o['fp']}, FN {o['fn']})")
    print(f"  false-pos    requirements {len(ov['clean_requirements_flagged'])}/{ov['clean_requirements']} "
          f"= {ov['false_positive_rate_requirements']}  {ov['clean_requirements_flagged'] or ''}")
    print(f"               decoy pairs  {len(ov['decoy_pairs_flagged'])}/{len(ov['decoy_pairs'])} "
          f"= {ov['false_positive_rate_pairs']}  {ov['decoy_pairs_flagged'] or ''}")
    print(f"  ungrounded   {det.stats['ungrounded_evidence_rate']}  (rejected findings: {det.stats['rejected_findings']})")
    for name, f in fam["by_family"].items():
        print(f"  {name:22} gold {f['gold_labels']:2}  TP {f['tp']:2}  FP {f['fp']:2}  FN {f['fn']:2}  "
              f"FN-rate {f['false_negative_rate']}")
    for s in fam["stacked_drop_merge_check"]:
        mark = "ok " if s["all_reported"] else "MISS"
        print(f"    {mark} {s['requirement_id']} expected {s['expected']} -> reported {s['reported']}")
    if tg:
        print(f"  tests        {tg.stats['accepted_tests']} accepted, {tg.stats['rejected_tests']} rejected, "
              f"invalid-test rate {tg.stats['invalid_test_rate']}")
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
