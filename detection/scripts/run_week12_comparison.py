#!/usr/bin/env python3
"""Week 12: does detect_v3's second look recover the dropped second issue without adding false positives?

  python scripts/run_week12_comparison.py --client anthropic --db-dir $env:TEMP\\specflow_w12   # PowerShell; about 50 calls
  python scripts/run_week12_comparison.py --client mock                                    # plumbing check only

detect_v2 (the default) and detect_v3 are run on the same day, with the same model, on four sets:
  probe_w12        the blind stacked-issue probe set, written by an independent annotator after v3 was frozen.
                   Neither prompt was written against it, so it is the set the decision rests on.
  adversarial, groupsim, student_b_draft
                   the existing sets, used only as a regression check (v3 must not lose a correct finding).

Three comparisons are written to results/evidence_week12/<client>/comparison.json:
  1. v3 against v2, end to end            the decision (rule below)
  2. inside v3: what the second look added the effect of the method alone, with no run-to-run noise, because v3's
                                          own main-pass findings are the baseline (second-look findings carry
                                          prompt_version "detect_v3/second_look_v1")
  3. v2 against v3's main pass             both are the same prompt, so this is the run-to-run variation

Promotion rule, fixed before any live run (docs/week12_detect_v3.md). detect_v3 becomes the default only if ALL hold:
  R1 on probe_w12, v3's F1 is higher than v2's
  R2 on probe_w12, v3's precision is no more than 0.05 below v2's
  R3 on the existing sets, v3 loses no finding that v2 got right
  R4 on the existing sets pooled, v3's precision is no more than 0.05 below v2's
  R5 across all sets, the second look itself added more correct findings than wrong ones
     (added 16 Nov 2026 after the first live run: R1-R4 passed although the second look had added nothing, so the
     gain was run-to-run noise in the main pass, which is the same prompt as v2. R5 makes the verdict depend on the
     method. The R1-R4-only verdict is still written to comparison.json for the record.)
The script reports the verdict; it does not change the default. That stays a one-line change plus a freeze record.

  --evaluate-only   recompute comparison.json from the run files already in the output folder (no model calls)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_week11_comparison import load_key  # noqa: E402

from specflow_detect.evaluation import load_gold, pred_keys  # noqa: E402

PROBE = "probe_w12"
SETS = {
    PROBE: "data/week12_stacked_probe_set.json",
    "adversarial": "data/week8_adversarial_set.json",
    "groupsim": "data/group_eval_set_SIMULATED.json",
    "student_b_draft": "data/annotated_eval_set_v1_DRAFT.json",
}
EXISTING = ("adversarial", "groupsim", "student_b_draft")
PROMPTS = ("detect_v2.md", "detect_v3.md")
MAX_PRECISION_DROP = 0.05


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def findings(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["findings"]


def is_second_look(f: dict) -> bool:
    return "/" in str(f.get("prompt_version", ""))


def gold_single_keys(gold: dict) -> set:
    return {("single", r["requirement_id"], l["issue_type"]) for r in gold["requirements"] for l in r["labels"]
            if not l.get("related_requirement_id")}


def prf(pred: set, gold: set, units: set | None = None) -> dict:
    if units is not None:
        pred = {k for k in pred if k[1] in units}
        gold = {k for k in gold if k[1] in units}
    tp, fp, fn = len(pred & gold), len(pred - gold), len(gold - pred)
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    rnd = lambda x: None if x is None else round(x, 4)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": rnd(p), "recall": rnd(r), "f1": rnd(f1)}


def single_keys(fs: list[dict]) -> set:
    return {k for k in pred_keys(fs) if k[0] == "single"}


def probe_breakdown(pred: set, gold_doc: dict) -> dict:
    """Per family; for the stacked family also how many requirements had both, one or none of their labels found."""
    gold = gold_single_keys(gold_doc)
    out = {}
    for fam in ("stacked", "single_with_lure", "clean"):
        ids = {r["requirement_id"] for r in gold_doc["requirements"] if r["family"] == fam}
        out[fam] = {"requirements": len(ids), **prf(pred, gold, ids)}
    found = Counter()
    for r in gold_doc["requirements"]:
        if r["family"] == "stacked":
            n = sum(("single", r["requirement_id"], l["issue_type"]) in pred for l in r["labels"])
            found[{2: "both", 1: "one", 0: "none"}[n]] += 1
    out["stacked"]["labels_found"] = {k: found.get(k, 0) for k in ("both", "one", "none")}
    out["clean_or_lure_requirements_with_any_false_positive"] = sorted(
        {k[1] for k in pred - gold
         if next(r["family"] for r in gold_doc["requirements"] if r["requirement_id"] == k[1]) != "stacked"})
    return out


def decide(p2: dict, p3: dict, ex2: dict, ex3: dict, lost_correct: list, second_look: dict) -> tuple[dict, str, str]:
    """The promotion rule. Returns (rules, verdict, verdict under R1-R4 only)."""
    drop = lambda a, b: (a or 0) - (b or 0)
    sl_right = sum(v["added_correct"] for v in second_look.values())
    sl_wrong = sum(v["added_wrong"] for v in second_look.values())
    rules = {
        "R1_probe_f1_higher": {"v2": p2["f1"], "v3": p3["f1"], "pass": (p3["f1"] or 0) > (p2["f1"] or 0)},
        "R2_probe_precision_drop_at_most_0.05": {"v2": p2["precision"], "v3": p3["precision"],
                                                 "pass": drop(p2["precision"], p3["precision"]) <= MAX_PRECISION_DROP + 1e-9},
        "R3_existing_sets_no_correct_finding_lost": {"lost": lost_correct, "pass": not lost_correct},
        "R4_existing_pooled_precision_drop_at_most_0.05": {"v2": ex2["precision"], "v3": ex3["precision"],
                                                           "pass": drop(ex2["precision"], ex3["precision"]) <= MAX_PRECISION_DROP + 1e-9},
        "R5_second_look_adds_more_correct_than_wrong": {"added_correct": sl_right, "added_wrong": sl_wrong,
                                                        "pass": sl_right > sl_wrong},
    }
    verdict = lambda keys: "promote detect_v3" if all(rules[k]["pass"] for k in keys) else "keep detect_v2"
    return rules, verdict(list(rules)), verdict([k for k in rules if not k.startswith("R5")])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", choices=["mock", "anthropic"], required=True)
    ap.add_argument("--model")
    ap.add_argument("--db-dir", help="where the per-run SQLite stores go (default: the output folder); use a local "
                                     "folder on a shared mount, where SQLite fails with 'disk I/O error'")
    ap.add_argument("--evaluate-only", action="store_true",
                    help="recompute comparison.json from the run files already in the output folder; no model calls")
    args = ap.parse_args()
    if args.client == "anthropic" and not args.evaluate_only:
        load_key()
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("ANTHROPIC_API_KEY not found (environment or detection/.env)")
            return 1
    out = ROOT / "results" / "evidence_week12" / args.client
    out.mkdir(parents=True, exist_ok=True)
    db_dir = Path(args.db_dir) if args.db_dir else out
    db_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable

    for prompt in ([] if args.evaluate_only else PROMPTS):
        tag = Path(prompt).stem
        for name, gold in SETS.items():
            cmd = [py, "scripts/run_detection.py", "--gold", gold, "--client", args.client, "--prompt", prompt,
                   "--out", str(out / f"{tag}_{name}.json"), "--db", str(db_dir / f"{tag}_{name}.db"),
                   "--findings-json", str(out / f"{tag}_{name}_findings.json"),
                   "--call-log", str(out / "call_log.jsonl")]
            if args.model:
                cmd += ["--model", args.model]
            run(cmd)
        sets = []
        for name in SETS:
            sets += ["--set", name, str(out / f"{tag}_{name}.json"), SETS[name]]
        run([py, "scripts/evaluate_week10.py", *sets, "--out", str(out / f"{tag}_metrics_all.json")])

    golds = {name: load_gold(ROOT / path) for name, path in SETS.items()}
    gk = {name: gold_single_keys(g) for name, g in golds.items()}
    v2 = {n: single_keys(findings(out / f"detect_v2_{n}.json")) for n in SETS}
    v3_all = {n: findings(out / f"detect_v3_{n}.json") for n in SETS}
    v3 = {n: single_keys(fs) for n, fs in v3_all.items()}
    v3_main = {n: single_keys([f for f in fs if not is_second_look(f)]) for n, fs in v3_all.items()}
    # pair findings are identical in method for v2 and v3; scored separately by evaluate_week10, not here

    cmp: dict = {"client": args.client, "scope": "single-mode findings (pair findings are unchanged by v3)",
                 "per_set": {}, "probe_families": {}, "second_look": {}, "v2_vs_v3_main_run_to_run": {},
                 "changes_v2_to_v3": {}}
    for n in SETS:
        cmp["per_set"][n] = {"detect_v2": prf(v2[n], gk[n]), "detect_v3": prf(v3[n], gk[n]),
                             "detect_v3_main_pass_only": prf(v3_main[n], gk[n])}
        added = v3[n] - v3_main[n]
        cmp["second_look"][n] = {"added": len(added), "added_correct": len(added & gk[n]),
                                 "added_wrong": len(added - gk[n]),
                                 "findings": [{"key": list(k), "correct": k in gk[n]} for k in sorted(added)]}
        cmp["v2_vs_v3_main_run_to_run"][n] = len(v2[n] ^ v3_main[n])
        cmp["changes_v2_to_v3"][n] = {
            "gained": [{"key": list(k), "correct": k in gk[n]} for k in sorted(v3[n] - v2[n])],
            "lost": [{"key": list(k), "was_correct": k in gk[n]} for k in sorted(v2[n] - v3[n])],
        }
    for tag, pred in (("detect_v2", v2[PROBE]), ("detect_v3", v3[PROBE]), ("detect_v3_main_pass_only", v3_main[PROBE])):
        cmp["probe_families"][tag] = probe_breakdown(pred, golds[PROBE])

    pool = lambda d: prf(set().union(*({(n,) + k for k in d[n]} for n in EXISTING)),
                         set().union(*({(n,) + k for k in gk[n]} for n in EXISTING)))
    ex2, ex3 = pool(v2), pool(v3)
    p2, p3 = cmp["per_set"][PROBE]["detect_v2"], cmp["per_set"][PROBE]["detect_v3"]
    lost_correct = [c for n in EXISTING for c in cmp["changes_v2_to_v3"][n]["lost"] if c["was_correct"]]
    rules, verdict, verdict_r1_r4 = decide(p2, p3, ex2, ex3, lost_correct, cmp["second_look"])
    cmp["existing_pooled"] = {"detect_v2": ex2, "detect_v3": ex3}
    cmp["promotion_rule"] = rules
    cmp["verdict"] = verdict
    cmp["verdict_under_r1_to_r4_only"] = verdict_r1_r4
    if args.client == "mock":
        cmp["verdict"] = "n/a (mock run: plumbing only)"
    lat = {}
    for tag in ("detect_v2", "detect_v3"):
        m = json.loads((out / f"{tag}_metrics_all.json").read_text(encoding="utf-8"))
        lat[tag] = {"p50": m["latency"]["all"]["p50"], "p95": m["latency"]["all"]["p95"],
                    "calls": m["latency"]["all"].get("calls")}
    cmp["latency"] = lat
    (out / "comparison.json").write_text(json.dumps(cmp, indent=2) + "\n", encoding="utf-8")

    fam = cmp["probe_families"]
    print(f"\nprobe set (blind): v2 P {p2['precision']} R {p2['recall']} F1 {p2['f1']}  |  "
          f"v3 P {p3['precision']} R {p3['recall']} F1 {p3['f1']}")
    print(f"stacked requirements with both issues found: v2 {fam['detect_v2']['stacked']['labels_found']['both']}/16, "
          f"v3 {fam['detect_v3']['stacked']['labels_found']['both']}/16")
    sl = cmp["second_look"]
    print("second look added (correct / wrong): " + ", ".join(
        f"{n} {sl[n]['added_correct']}/{sl[n]['added_wrong']}" for n in SETS))
    print(f"existing sets pooled precision: v2 {ex2['precision']}  v3 {ex3['precision']}; correct findings lost: {len(lost_correct)}")
    for k, r in rules.items():
        print(f"  {k}: {'PASS' if r['pass'] else 'FAIL'}")
    print(f"verdict: {cmp['verdict']}   (under R1-R4 only: {cmp.get('verdict_under_r1_to_r4_only')})")
    print(f"wrote {out / 'comparison.json'}")
    if args.client == "mock":
        print("MOCK: keyword heuristics, not a model; the numbers mean nothing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
