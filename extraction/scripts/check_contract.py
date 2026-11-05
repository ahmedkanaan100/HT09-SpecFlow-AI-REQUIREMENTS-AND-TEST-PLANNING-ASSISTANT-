#!/usr/bin/env python3
"""Week 9 schema check: does extraction output flow through all four modules without format drift?

  python extraction/scripts/check_contract.py                     # from the repo root, detection venv active
  python extraction/scripts/check_contract.py --frontend-ref origin/ahmad-weeks8-9-reviewer-traceability
  python extraction/scripts/check_contract.py --json out/contract_check.json

Checks (each PASS/FAIL with the reason):
  1  schema mirror      extraction/schemas/requirement.schema.json == detection/schemas/upstream/ copy
  2  records valid      every record from every sample/fixture validates against the schema
  3  no undeclared      records and the envelope carry no field the schema / docs do not declare
  4  candidate pairs    Khalid's detect_candidates() output validates against candidate_pair.schema.json and
                        only names requirement ids that exist
  5  detection          Amyn's Detector accepts every record (none rejected); findings validate against
                        finding.schema.json; evidence offsets slice the requirement text
  6  API pass-through   POST /api/analyze/json returns the records byte-for-byte (no field dropped or renamed)
  7  UI contract        every requirement field in Ahmed's frontend/src/types/contract.ts is declared in the schema
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXTRACTION = REPO / "extraction"
DETECTION = REPO / "detection"
sys.path[:0] = [str(EXTRACTION), str(DETECTION)]

from jsonschema import Draft202012Validator  # noqa: E402

from specflow_extract import ExtractionError, extract_file  # noqa: E402

ENVELOPE_KEYS = {"schema_version", "extractor_version", "source_doc", "doc_id", "version", "document_sha256",
                 "offsets", "document_length", "pages", "stats", "warnings", "requirements", "document_text"}


def corpus() -> list[Path]:
    dirs = [EXTRACTION / "samples", EXTRACTION / "tests/fixtures/messy", EXTRACTION / "tests/fixtures/edge",
            REPO / "docs", DETECTION / "samples"]
    return sorted(p for d in dirs if d.is_dir() for p in d.iterdir() if p.suffix in (".pdf", ".docx", ".txt", ".md"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frontend-ref", help="git ref to read frontend/src/types/contract.ts from (default: working tree)")
    ap.add_argument("--json", help="write results as JSON")
    args = ap.parse_args()
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    schema_path = EXTRACTION / "schemas/requirement.schema.json"
    mirror_path = DETECTION / "schemas/upstream/requirement.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    same = schema_path.read_bytes() == mirror_path.read_bytes()
    check("1 schema mirror", same, "identical" if same else f"{mirror_path.relative_to(REPO)} differs: copy the extraction schema over it")

    validator = Draft202012Validator(schema)
    declared = set(schema["properties"])
    docs, records, errors, undeclared = 0, [], [], set()
    by_doc: dict[str, list[dict]] = {}
    for path in corpus():
        try:
            res = extract_file(path)
        except ExtractionError as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        docs += 1
        env = res.to_dict(include_text=True)
        undeclared |= {f"envelope.{k}" for k in set(env) - ENVELOPE_KEYS}
        for r in res.records:
            errors += [f"{path.name} {r['requirement_id']}: {e.message}" for e in validator.iter_errors(r)]
            undeclared |= set(r) - declared
        records += res.records
        by_doc[path.name] = res.records
    check("2 records valid", not errors and bool(records), f"{len(records)} records from {docs} documents"
          + (f"; {len(errors)} errors, first: {errors[0]}" if errors else ""))
    check("3 no undeclared", not undeclared, "none" if not undeclared else ", ".join(sorted(undeclared)))

    # 4 - Khalid's candidate detection on each document's records
    from specflow_detect.candidate_detection import detect_candidates
    from specflow_detect.schemas import load_schema
    pair_v = Draft202012Validator(load_schema("upstream/candidate_pair.schema.json"))
    n_pairs, pair_errs = 0, []
    for name, recs in by_doc.items():
        ids = {r["requirement_id"] for r in recs}
        for p in detect_candidates(recs):
            n_pairs += 1
            pair_errs += [f"{name}: {e.message}" for e in pair_v.iter_errors(p)]
            if not {p["id_a"], p["id_b"]} <= ids:
                pair_errs.append(f"{name}: pair names an unknown id {p}")
    check("4 candidate pairs", not pair_errs, f"{n_pairs} pairs over {len(by_doc)} documents"
          + (f"; first error: {pair_errs[0]}" if pair_errs else ""))

    # 5 - Amyn's detector (mock LLM, in-memory store) on every document
    from specflow_detect.llm_client import MockClient
    from specflow_detect.pipeline import DetectConfig, Detector
    from specflow_detect.storage import FindingStore
    find_v = Draft202012Validator(load_schema("finding.schema.json"))
    det_errs, n_find = [], 0
    for name, recs in by_doc.items():
        if not recs:
            continue
        run = Detector(MockClient(), DetectConfig(), store=FindingStore(":memory:")).run(recs, None, input_label=name)
        if run.rejected_inputs:
            det_errs.append(f"{name}: rejected inputs {run.rejected_inputs[:2]}")
        texts = {r["requirement_id"]: r["text"] for r in recs}
        for f in run.findings:
            n_find += 1
            det_errs += [f"{name} {f['finding_id']}: {e.message}" for e in find_v.iter_errors(f)]
            if texts[f["requirement_id"]][f["evidence_char_start"]:f["evidence_char_end"]] != f["evidence_quote"]:
                det_errs.append(f"{name} {f['finding_id']}: evidence offsets do not slice the requirement text")
    check("5 detection", not det_errs, f"all records accepted, {n_find} findings schema-valid"
          if not det_errs else f"{len(det_errs)} problems, first: {det_errs[0]}")

    # 6 - API pass-through (what the UI actually receives)
    import os
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(SPECFLOW_DB=f"{tmp}/s.db", SPECFLOW_CALL_LOG=f"{tmp}/c.jsonl", SPECFLOW_OUTPUT_DIR=f"{tmp}/out")
        from fastapi.testclient import TestClient
        from specflow_detect import api
        api.set_client_for_tests(MockClient())
        try:
            sample = by_doc["door_controller_spec_v1.pdf"]
            resp = TestClient(api.app).post("/api/analyze/json", json={"requirements": sample, "candidate_pairs": [],
                                                                      "generate_tests": False})
            got = resp.json()["workspace"]["requirements"] if resp.status_code == 200 else None
        finally:
            api.set_client_for_tests(None)
    same = got == sample
    check("6 API pass-through", same, f"{len(sample)} records round-trip unchanged" if same else
          f"HTTP {resp.status_code}; " + ("records differ" if got is not None else resp.text[:200]))

    # 7 - Ahmed's TypeScript contract
    rel = "frontend/src/types/contract.ts"
    if args.frontend_ref:
        ts = subprocess.run(["git", "-C", str(REPO), "show", f"{args.frontend_ref}:{rel}"], capture_output=True, text=True).stdout
    else:
        ts = (REPO / rel).read_text(encoding="utf-8")
    m = re.search(r"export type ContractRequirement = \{(.*?)\n\};", ts, re.S)
    ui_fields = set()
    if m:
        depth = 0
        for line in m.group(1).splitlines():
            f = re.match(r"\s*(\w+)\??:", line)
            if f and depth == 0:
                ui_fields.add(f.group(1))           # top-level field only; nested object members are not fields
            depth += line.count("{") - line.count("}")
    missing = ui_fields - declared
    check("7 UI contract", bool(ui_fields) and not missing,
          f"{len(ui_fields)} fields ({args.frontend_ref or 'working tree'}) all declared; UI does not read yet: "
          f"{', '.join(sorted(declared - ui_fields)) or '-'}" if ui_fields and not missing
          else f"not declared in schema: {', '.join(sorted(missing))}" if missing else "ContractRequirement not found")

    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:{width}}  {detail}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps([{"check": n, "ok": ok, "detail": d} for n, ok, d in results], indent=2) + "\n")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
