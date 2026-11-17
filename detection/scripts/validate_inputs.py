#!/usr/bin/env python3
"""Check Student A's requirements file and Student B's candidate-pairs file BEFORE spending tokens on them.

  python scripts/validate_inputs.py --requirements path/to/A_output.json --pairs path/to/B_pairs.json
  python scripts/validate_inputs.py --requirements A.json --source path/to/original.txt   # also checks char offsets

Checks: each record against schemas/upstream/*.schema.json, duplicate requirement IDs, empty/heading-only
texts (they will be skipped), offsets that do not slice back to the text (with --source), pairs that point
at unknown IDs, self-pairs and (a,b)/(b,a) duplicates. Exit code 1 when anything would be rejected.
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from specflow_detect.pipeline import load_pairs_file, load_requirements_file
from specflow_detect.preprocess import classify_text
from specflow_detect.schemas import load_schema


def _schema_errors(schema_rel: str, rec) -> list[str]:
    v = Draft202012Validator(load_schema(schema_rel))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<record>'}: {e.message}" for e in v.iter_errors(rec)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requirements", required=True)
    ap.add_argument("--pairs")
    ap.add_argument("--source", help="original document text, to verify char_start/char_end")
    args = ap.parse_args()

    problems, warnings = [], []
    reqs = load_requirements_file(args.requirements)
    ids = Counter()
    texts = {}
    for i, r in enumerate(reqs):
        for e in _schema_errors("upstream/requirement.schema.json", r):
            problems.append(f"requirement #{i}: {e}")
        if isinstance(r, dict) and isinstance(r.get("requirement_id"), str):
            ids[r["requirement_id"]] += 1
            texts[r["requirement_id"]] = r.get("text")
            pre = classify_text(r.get("text"))
            if pre.status in ("empty", "heading"):
                warnings.append(f"{r['requirement_id']}: {pre.detail} (will be skipped, not sent to the LLM)")
    for rid, n in ids.items():
        if n > 1:
            problems.append(f"requirement_id {rid!r} appears {n} times (only the first is used)")

    if args.source:
        src = Path(args.source).read_text(encoding="utf-8")
        bad = 0
        for r in reqs:
            if isinstance(r, dict) and isinstance(r.get("char_start"), int) and isinstance(r.get("char_end"), int):
                if src[r["char_start"]:r["char_end"]] != r.get("text"):
                    bad += 1
                    if bad <= 5:
                        problems.append(f"{r.get('requirement_id')}: source[char_start:char_end] does not equal text")
        if bad > 5:
            problems.append(f"... {bad - 5} more offset mismatches")

    n_pairs = 0
    if args.pairs:
        pairs = load_pairs_file(args.pairs)
        n_pairs = len(pairs)
        seen = set()
        for i, p in enumerate(pairs):
            for e in _schema_errors("upstream/candidate_pair.schema.json", p):
                problems.append(f"pair #{i}: {e}")
            if not isinstance(p, dict):
                continue
            a, b = p.get("id_a"), p.get("id_b")
            if a == b:
                problems.append(f"pair #{i}: {a!r} is paired with itself")
            for x in (a, b):
                if isinstance(x, str) and x not in texts:
                    problems.append(f"pair #{i}: unknown requirement id {x!r}")
            key = frozenset((a, b))
            if key in seen:
                warnings.append(f"pair #{i}: ({a}, {b}) duplicates an earlier pair (it will be judged once)")
            seen.add(key)

    print(f"requirements: {len(reqs)} records, {len(ids)} unique ids;  pairs: {n_pairs}")
    for w in warnings:
        print("  warning:", w)
    for p in problems:
        print("  PROBLEM:", p)
    print("OK - inputs match the agreed formats" if not problems else f"{len(problems)} problem(s) found")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
