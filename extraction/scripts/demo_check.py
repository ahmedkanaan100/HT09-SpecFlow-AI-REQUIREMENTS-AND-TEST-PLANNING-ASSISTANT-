#!/usr/bin/env python3
"""Week 9 full-pipeline demo check, driven through the real API (what the UI calls), isolated DB.

  python extraction/scripts/demo_check.py                          # mock LLM (offline)
  python extraction/scripts/demo_check.py --client anthropic       # live model; needs ANTHROPIC_API_KEY
  python extraction/scripts/demo_check.py --doc path/to/spec.pdf

Steps: ingest (upload a PDF) -> detect -> propose tests -> reviewer accept / reject / edit -> decisions persist
after re-uploading the same document -> traceability (every requirement -> its findings -> its tests) ->
source highlighting reaches the UI (offsets slice the document text; PDF boxes present).
The traceability *report export* is built in the browser (frontend/src/lib/traceability.ts); its validator
(detection/scripts/validate_traceability_report.py) checks a downloaded report.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "extraction"), str(REPO / "detection")]

STEPS: list[tuple[str, bool, str]] = []


def step(name: str, ok: bool, detail: str) -> bool:
    STEPS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name:28} {detail}", flush=True)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", default=str(REPO / "extraction/samples/door_controller_spec_v1.pdf"))
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(SPECFLOW_DB=f"{tmp}/s.db", SPECFLOW_CALL_LOG=f"{tmp}/c.jsonl", SPECFLOW_OUTPUT_DIR=f"{tmp}/out",
                          SPECFLOW_CLIENT=args.client)
        from fastapi.testclient import TestClient
        from specflow_detect import api
        from specflow_detect.llm_client import MockClient
        from specflow_extract import extract_file
        if args.client == "mock":
            api.set_client_for_tests(MockClient())
        http = TestClient(api.app)
        doc = Path(args.doc)
        mime = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[doc.suffix.lower()]

        def upload():
            return http.post("/api/analyze", files={"file": (doc.name, doc.read_bytes(), mime)})

        r = upload()
        if not step("ingest + detect + tests", r.status_code == 200, f"HTTP {r.status_code}"
                    + (f" {r.text[:200]}" if r.status_code != 200 else "")):
            return 1
        ws = r.json()["workspace"]
        reqs, finds, tests = ws["requirements"], ws["findings"], ws["test_cases"]
        checked = sum(s["detection"] and s["detection"]["status"] == "checked" for s in ws["requirement_status"].values())
        step("ingest", len(reqs) > 0, f"{len(reqs)} requirements from {doc.name}")
        step("detect", checked == len(reqs), f"{checked}/{len(reqs)} checked, {len(finds)} findings")
        step("propose tests", len(tests) > 0, f"{len(tests)} test cases")

        # reviewer decisions: accept one finding, reject one, edit one; approve one test
        decided = {}
        if len(finds) >= 3:
            a, b, c = finds[0]["finding_id"], finds[1]["finding_id"], finds[2]["finding_id"]
            ok = all(http.patch(f"/api/findings/{fid}", json=body).status_code == 200 for fid, body in (
                (a, {"status": "accepted"}), (b, {"status": "not_accepted"}),
                (c, {"explanation": "Reviewer: the limit is in section 5, not here."})))
            decided = {a: "accepted", b: "not_accepted", c: "changed"}
            step("reviewer accept/reject/edit", ok, "3 findings decided")
        else:
            step("reviewer accept/reject/edit", False, f"need >= 3 findings, got {len(finds)}")
        t0 = tests[0]["test_case_id"] if tests else None
        if t0:
            step("reviewer approve test", http.patch(f"/api/test-cases/{t0}", json={"status": "approved"}).status_code == 200, t0)

        # persistence: re-upload the same document; decisions and the approved test must survive
        r2 = upload()
        ws2 = r2.json()["workspace"] if r2.status_code == 200 else {"findings": [], "test_cases": [], "requirements": []}
        status = {f["finding_id"]: f["status"] for f in ws2["findings"]}
        kept = all(status.get(fid) == st for fid, st in decided.items())
        tkept = any(t["test_case_id"] == t0 and t["status"] == "approved" for t in ws2["test_cases"])
        step("decisions persist on re-run", r2.status_code == 200 and kept and tkept,
             f"{sum(status.get(f) == s for f, s in decided.items())}/{len(decided)} findings, approved test {'kept' if tkept else 'LOST'}")
        same_ids = [x["requirement_id"] for x in ws2["requirements"]] == [x["requirement_id"] for x in reqs]
        step("stable ids on re-run", same_ids, f"{len(ws2['requirements'])} ids unchanged" if same_ids else "ids changed")

        # traceability: every finding and test links to a known requirement (and test -> its finding)
        ids = {x["requirement_id"] for x in ws2["requirements"]}
        fids = {f["finding_id"] for f in ws2["findings"]}
        orphans = [f["finding_id"] for f in ws2["findings"] if f["requirement_id"] not in ids
                   or (f["related_requirement_id"] and f["related_requirement_id"] not in ids)]
        orphans += [t["test_case_id"] for t in ws2["test_cases"] if t["requirement_id"] not in ids
                    or (t["finding_id"] and t["finding_id"] not in fids)]
        covered = {t["requirement_id"] for t in ws2["test_cases"]}
        step("traceability links", not orphans, f"0 orphans; {len(covered)}/{len(ids)} requirements have a test"
             if not orphans else f"orphans: {orphans[:3]}")

        # source highlighting as the UI receives it
        res = extract_file(doc)
        bad = [x["requirement_id"] for x in ws2["requirements"]
               if "".join(res.document_text[h["char_start"]:h["char_end"]] for h in x.get("highlight", [])) != x.get("source_text")]
        with_boxes = sum(all(h["boxes"] for h in x["highlight"]) for x in ws2["requirements"] if x.get("highlight"))
        step("source highlighting", not bad, f"{len(ws2['requirements'])} spans exact, {with_boxes} with PDF boxes"
             if not bad else f"mismatch: {bad[:3]}")
        api.set_client_for_tests(None)

    failed = [n for n, ok, _ in STEPS if not ok]
    print(f"\n{'ALL PASS' if not failed else 'FAILED: ' + ', '.join(failed)}  (client: {args.client})")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
