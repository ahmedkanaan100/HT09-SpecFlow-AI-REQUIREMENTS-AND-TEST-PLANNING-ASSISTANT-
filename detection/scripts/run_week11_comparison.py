#!/usr/bin/env python3
"""Week 11: measure the targeted prompt change. detect_v1 and detect_v2, same day, same sets, same model.

  python scripts/run_week11_comparison.py --client anthropic      # about 32 calls; needs ANTHROPIC_API_KEY (.env)
  python scripts/run_week11_comparison.py --client mock           # plumbing check only, no model

Writes results/evidence_week11/<client>/: one run JSON per (prompt, set), the Week 10 metrics per prompt, and
comparison.json, which answers the question the change was made for:
  - did the four target errors flip?  (AD12 and G27 second issue found; AD17 and G16 false positive gone)
  - what else changed?                 (every finding gained or lost on any set, so a regression is visible)
  - the pooled held-out figure and the Student B draft set, v1 vs v2

v1 is re-run rather than reused from 29 Oct, so the comparison is not confounded by model drift between dates,
and the v1-vs-v1 difference from 29 Oct is reported as run-to-run variation.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from specflow_detect.evaluation import load_gold, pred_keys  # noqa: E402

SETS = {
    "adversarial": "data/week8_adversarial_set.json",
    "groupsim": "data/group_eval_set_SIMULATED.json",
    "student_b_draft": "data/annotated_eval_set_v1_DRAFT.json",
}
HELD_OUT_POOLED = ("adversarial", "groupsim")
PROMPTS = ("detect_v1.md", "detect_v2.md")
TARGETS = [  # (set, requirement, issue type, what v2 should do)
    ("adversarial", "AD12", "ambiguous", "find"),
    ("groupsim", "G27", "ambiguous", "find"),
    ("adversarial", "AD17", "missing_measure", "drop"),
    ("groupsim", "G16", "missing_measure", "drop"),
]
OCT29 = {"adversarial": "results/evidence_week9/adversarial_detection.json",
         "groupsim": "results/evidence_week9/groupsim_detection.json"}


def load_key() -> None:
    """ANTHROPIC_API_KEY (+ optional ANTHROPIC_WORKSPACE_ID, SPECFLOW_MODEL) from detection/.env unless already set.
    Same loader as collect_evidence.py; the key is never printed. Child processes inherit it."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        k, v = k.strip(), v.split(" #")[0].strip().strip('"').strip("'")
        if k in ("ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID", "SPECFLOW_MODEL") and v and not os.environ.get(k):
            os.environ[k] = v


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def keys(path: Path) -> set:
    return set(pred_keys(json.loads(path.read_text(encoding="utf-8"))["findings"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", choices=["mock", "anthropic"], required=True)
    ap.add_argument("--model")
    ap.add_argument("--db-dir", help="where the per-run SQLite stores go (default: the output folder). Use a local "
                                     "folder when the repository sits on a network or shared mount, where SQLite "
                                     "locking fails with 'disk I/O error'.")
    args = ap.parse_args()
    if args.client == "anthropic":
        load_key()
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("ANTHROPIC_API_KEY not found (environment or detection/.env)")
            return 1
    out = ROOT / "results" / "evidence_week11" / args.client
    out.mkdir(parents=True, exist_ok=True)
    db_dir = Path(args.db_dir) if args.db_dir else out
    db_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable

    for prompt in PROMPTS:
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
        pooled = []
        for name in HELD_OUT_POOLED:
            pooled += ["--set", name, str(out / f"{tag}_{name}.json"), SETS[name]]
        run([py, "scripts/evaluate_week10.py", *pooled, "--out", str(out / f"{tag}_metrics_heldout.json")])

    def m(tag, which):
        return json.loads((out / f"{tag}_metrics_{which}.json").read_text(encoding="utf-8"))

    comparison = {"client": args.client, "targets": [], "changes": {}, "summary": {}}
    for set_name, rid, it, want in TARGETS:
        got = {tag: ("single", rid, it) in keys(out / f"{tag}_{set_name}.json") for tag in ("detect_v1", "detect_v2")}
        right = lambda reported: reported if want == "find" else not reported
        r1, r2 = right(got["detect_v1"]), right(got["detect_v2"])
        status = {(False, True): "fixed", (False, False): "still_wrong",
                  (True, True): "already_right_in_v1_rerun", (True, False): "regressed"}[(r1, r2)]
        comparison["targets"].append({"set": set_name, "requirement_id": rid, "issue_type": it, "v2_should": want,
                                      "reported_v1": got["detect_v1"], "reported_v2": got["detect_v2"],
                                      "status": status, "fixed": status == "fixed"})
    for name, gold in SETS.items():
        gk = {("single", r["requirement_id"], l["issue_type"]) if not l.get("related_requirement_id") else None
              for r in load_gold(ROOT / gold)["requirements"] for l in r["labels"]}
        a, b = keys(out / f"detect_v1_{name}.json"), keys(out / f"detect_v2_{name}.json")
        comparison["changes"][name] = {
            "gained_by_v2": [{"key": list(k), "correct": k in gk} for k in sorted(b - a)],
            "lost_by_v2": [{"key": list(k), "was_correct": k in gk} for k in sorted(a - b)],
        }
        if name in OCT29 and args.client == "anthropic":
            prev = set(pred_keys(json.loads((ROOT / OCT29[name]).read_text(encoding="utf-8"))["findings"]))
            comparison["changes"][name]["v1_vs_29_oct_differences"] = len(prev ^ a)
    for tag in ("detect_v1", "detect_v2"):
        h, a = m(tag, "heldout"), m(tag, "all")
        comparison["summary"][tag] = {
            "held_out_pooled": {k: h["pooled"]["prf"][k] for k in ("precision", "recall", "f1", "precision_ci95", "recall_ci95")},
            "kappa_held_out": h["pooled"]["agreement"]["overall"]["kappa"],
            "student_b_draft": {k: a["sets"]["student_b_draft"]["prf"][k] for k in ("precision", "recall", "f1")},
            "unsupported_rate": a["pooled"]["unsupported_claims"]["rate_proposed"],
            "latency_p50": a["latency"]["all"]["p50"], "latency_p95": a["latency"]["all"]["p95"],
        }
    (out / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    fixed = sum(t["fixed"] for t in comparison["targets"])
    print(f"\ntargets fixed by v2: {fixed}/{len(TARGETS)}")
    for tag, s in comparison["summary"].items():
        print(f"{tag}: held-out P {s['held_out_pooled']['precision']} R {s['held_out_pooled']['recall']}  "
              f"Student B draft P {s['student_b_draft']['precision']} R {s['student_b_draft']['recall']}")
    print(f"wrote {out / 'comparison.json'}")
    if args.client == "mock":
        print("MOCK: the mock client ignores the prompt, so v1 and v2 are identical by construction.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
