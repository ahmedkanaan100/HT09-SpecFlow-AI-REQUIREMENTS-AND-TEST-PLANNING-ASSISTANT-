#!/usr/bin/env python3
"""Week 9: full-pipeline demo readiness check.

  python scripts/demo_readiness.py --client anthropic --document ../extraction/samples/door_controller_spec_v1.pdf

Walks the chain the Week 9 demo has to survive, through the same REST API Student D's UI calls, and prints
PASS/FAIL per stage:

  1 ingest             Student A's extractor turns the uploaded document into requirement records
  2 detect             the LLM finds issues and every one of them survives the grounding checks
  3 propose tests      every finding and every clean requirement ends up with a test case
  4 reviewer decision  accept / reject / edit are saved and still there on re-read
  5 traceability       requirement -> finding -> test chains resolve, with no orphans
  6 schema drift       every object the API returns still matches the agreed contract schemas

Exit code is 0 only when every stage passes. A traceability export (CSV + JSON) is written to --out, which
is the artefact Student D's traceability matrix is built from.
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import csv
import json
import os
import time
from pathlib import Path

from jsonschema import Draft202012Validator

from specflow_detect import api, constants as C
from specflow_detect.llm_client import make_client
from specflow_detect.schemas import load_schema
from specflow_detect.validator import locate_quote, pair_key

ROOT = Path(__file__).resolve().parents[1]


def load_key() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        k, v = k.strip(), v.split(" #")[0].strip().strip('"').strip("'")
        if k in ("ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID", "SPECFLOW_MODEL") and v and not os.environ.get(k):
            os.environ[k] = v


class Stage:
    """One demo stage: a list of named checks, each pass/fail with a detail line."""

    def __init__(self, number: int, name: str):
        self.number, self.name, self.checks, self.seconds = number, name, [], 0.0

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        self.checks.append({"check": label, "pass": bool(ok), "detail": detail})
        return bool(ok)

    @property
    def passed(self) -> bool:
        return all(c["pass"] for c in self.checks) and bool(self.checks)

    def to_dict(self) -> dict:
        return {"stage": self.number, "name": self.name, "pass": self.passed,
                "seconds": round(self.seconds, 2), "checks": self.checks}

    def print(self) -> None:
        print(f"{'PASS' if self.passed else 'FAIL'}  {self.number}. {self.name:<20} ({self.seconds:5.1f} s)")
        for c in self.checks:
            print(f"        {'ok  ' if c['pass'] else 'FAIL'} {c['check']}{(' - ' + c['detail']) if c['detail'] else ''}")


def schema_errors(rel: str, obj) -> list[str]:
    v = Draft202012Validator(load_schema(rel))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<record>'}: {e.message}" for e in v.iter_errors(obj)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    ap.add_argument("--model")
    ap.add_argument("--document", default="../extraction/samples/door_controller_spec_v1.pdf")
    ap.add_argument("--work", default="output/week9")
    ap.add_argument("--out", default="results/evidence_week9")
    args = ap.parse_args()

    from fastapi.testclient import TestClient

    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    doc = (ROOT / args.document).resolve() if not Path(args.document).is_absolute() else Path(args.document)

    db = work / "demo.db"
    if db.exists():
        db.unlink()
    os.environ["SPECFLOW_DB"] = str(db)
    os.environ["SPECFLOW_CALL_LOG"] = str(out / "call_log.jsonl")
    os.environ["SPECFLOW_OUTPUT_DIR"] = str(work / "demo_out")

    load_key()
    client = make_client(args.client, args.model)
    api.set_client_for_tests(client)
    http = TestClient(api.app)
    print(f"client={args.client} model={client.model}\ndocument={doc.name}\n")

    stages, t0 = [], time.perf_counter()

    # ---------------------------------------------------------------- 1 ingest
    s = Stage(1, "ingest")
    t = time.perf_counter()
    with doc.open("rb") as fh:
        resp = http.post("/api/analyze", files={"file": (doc.name, fh)})
    s.seconds = time.perf_counter() - t
    s.check(resp.status_code == 200, "POST /api/analyze returns 200",
            f"status {resp.status_code}; this one call covers ingest, detect and test generation")
    body = resp.json() if resp.status_code == 200 else {}
    ws = body.get("workspace", {})
    reqs = ws.get("requirements", [])
    s.check(bool(reqs), "document produced requirement records", f"{len(reqs)} requirements")
    bad = [r["requirement_id"] for r in reqs if schema_errors("upstream/requirement.schema.json", r)]
    s.check(not bad, "every requirement matches the upstream schema", f"bad: {bad[:3]}")
    s.check(len({r["requirement_id"] for r in reqs}) == len(reqs), "requirement IDs are unique")
    s.check(all(r.get("text", "").strip() for r in reqs), "no empty requirement text reached the store")
    stages.append(s)

    # ---------------------------------------------------------------- 2 detect
    s = Stage(2, "detect")
    det = (body.get("summary") or {}).get("detection") or {}
    stats = det.get("stats", {})
    findings = ws.get("findings", [])
    texts = {r["requirement_id"]: r.get("text", "") for r in reqs}
    s.seconds = round(stats.get("latency_s_total") or 0.0, 2)
    if args.client == "mock":
        s.check(det.get("is_mock") is True, "detection ran (offline mock - NOT demo evidence)",
                f"model {det.get('model')}; re-run with --client anthropic for the real check")
    else:
        s.check(det.get("is_mock") is False, "detection ran against the real model",
                f"model {det.get('model')}")
    s.check(stats.get("requirements_checked", 0) > 0, "requirements were sent to the model",
            f"{stats.get('requirements_checked')} checked, {stats.get('llm_calls')} calls")
    s.check(all(not schema_errors("finding.schema.json", f) for f in findings),
            "every finding matches the finding schema", f"{len(findings)} findings")
    ungrounded = [f["finding_id"] for f in findings
                  if locate_quote(f.get("evidence_quote", ""), texts.get(f["requirement_id"], "")) is None]
    s.check(not ungrounded, "every evidence quote is verbatim in its requirement", f"ungrounded: {ungrounded[:3]}")
    s.check(stats.get("ungrounded_evidence_rate") in (0, 0.0, None),
            "no finding was rejected as ungrounded", f"rate {stats.get('ungrounded_evidence_rate')}")
    pairs_seen = {pair_key(f["requirement_id"], f["related_requirement_id"])
                  for f in findings if f.get("related_requirement_id")}
    s.check(all(f["issue_type"] in C.ISSUE_TYPES for f in findings), "every issue type is in the closed list")
    s.check(True, "pair findings reported", f"{len(pairs_seen)} pair(s)")
    stages.append(s)

    # ---------------------------------------------------------------- 3 propose tests
    s = Stage(3, "propose tests")
    tests = ws.get("test_cases", [])
    tg = (body.get("summary") or {}).get("testgen") or {}
    s.seconds = round((tg.get("stats") or {}).get("latency_s_total") or 0.0, 2)
    s.check(bool(tests), "test cases were generated", f"{len(tests)} tests")
    s.check(all(not schema_errors("test_case.schema.json", t) for t in tests),
            "every test case matches the test-case schema")
    covered = {t["finding_id"] for t in tests if t.get("finding_id")}
    missing = [f["finding_id"] for f in findings if f["status"] != "not_accepted" and f["finding_id"] not in covered]
    s.check(not missing, "every live finding has a test", f"missing: {missing[:3]}")
    with_finding = {f["requirement_id"] for f in findings}
    direct = {t["requirement_id"] for t in tests if not t.get("finding_id")}
    uncovered = [r["requirement_id"] for r in reqs
                 if r["requirement_id"] not in with_finding and r["requirement_id"] not in direct]
    s.check(not uncovered, "every requirement with no finding has a direct test", f"uncovered: {uncovered[:3]}")
    s.check((tg.get("stats") or {}).get("invalid_test_rate") in (0, 0.0, None),
            "no test was rejected as invalid", f"rate {(tg.get('stats') or {}).get('invalid_test_rate')}")
    stages.append(s)

    # ---------------------------------------------------------------- 4 reviewer decision
    s = Stage(4, "reviewer decision")
    t = time.perf_counter()
    if findings:
        acc, rej = findings[0]["finding_id"], findings[-1]["finding_id"]
        r1 = http.patch(f"/api/findings/{acc}", json={"status": "accepted"})
        r2 = http.patch(f"/api/findings/{rej}", json={"status": "not_accepted"})
        s.check(r1.status_code == 200 and r2.status_code == 200, "accept and reject are accepted by the API")
        back = {f["finding_id"]: f for f in http.get("/api/findings").json()}
        s.check(back.get(acc, {}).get("status") == "accepted", "accept persisted", f"{back.get(acc, {}).get('status')}")
        s.check(back.get(rej, {}).get("status") == "not_accepted", "reject persisted")
    else:
        s.check(False, "there is at least one finding to review", "no findings produced")
    if tests:
        tc = tests[0]["test_case_id"]
        edited = "Edited by the reviewer during the Week 9 demo readiness check."
        r3 = http.patch(f"/api/test-cases/{tc}", json={"status": "changed", "expected_result": edited})
        s.check(r3.status_code == 200, "edit is accepted by the API", f"status {r3.status_code}")
        again = {x["test_case_id"]: x for x in http.get("/api/test-cases").json()}
        s.check(again.get(tc, {}).get("expected_result") == edited, "edited text persisted")
        s.check(again.get(tc, {}).get("status") == "changed", "edited status persisted")
        regen = http.post("/api/test-cases/regenerate")
        s.check(regen.status_code == 200, "regenerate runs after review", f"status {regen.status_code}")
        after = {x["test_case_id"]: x for x in http.get("/api/test-cases").json()}
        s.check(after.get(tc, {}).get("expected_result") == edited,
                "a reviewed test is not overwritten by a re-run")
    else:
        s.check(False, "there is at least one test to edit", "no tests produced")
    s.seconds = time.perf_counter() - t
    stages.append(s)

    # ---------------------------------------------------------------- 5 traceability
    s = Stage(5, "traceability")
    ws2 = http.get("/api/workspace").json()
    reqs2 = ws2["requirements"]
    f2, t2 = ws2["findings"], ws2["test_cases"]
    rid_set = {r["requirement_id"] for r in reqs2}
    fid_set = {f["finding_id"] for f in f2}
    orphan_f = [f["finding_id"] for f in f2 if f["requirement_id"] not in rid_set]
    orphan_t = [x["test_case_id"] for x in t2 if x["requirement_id"] not in rid_set]
    dangling = [x["test_case_id"] for x in t2 if x.get("finding_id") and x["finding_id"] not in fid_set]
    s.check(not orphan_f, "no finding points at a missing requirement", f"{orphan_f[:3]}")
    s.check(not orphan_t, "no test points at a missing requirement", f"{orphan_t[:3]}")
    s.check(not dangling, "no test points at a missing finding", f"{dangling[:3]}")
    rows = []
    for r in reqs2:
        rid = r["requirement_id"]
        rf = [f for f in f2 if f["requirement_id"] == rid]
        rt = [x for x in t2 if x["requirement_id"] == rid]
        rows.append({
            "requirement_id": rid, "requirement_text": r.get("text", ""),
            "findings": len(rf), "issue_types": "; ".join(sorted({f["issue_type"] for f in rf})),
            "finding_ids": "; ".join(f["finding_id"] for f in rf),
            "finding_statuses": "; ".join(sorted({f["status"] for f in rf})),
            "test_cases": len(rt), "test_case_ids": "; ".join(x["test_case_id"] for x in rt),
            "test_statuses": "; ".join(sorted({x["status"] for x in rt})),
        })
    s.check(all(r["test_cases"] > 0 for r in rows), "every requirement reaches at least one test",
            f"{sum(1 for r in rows if not r['test_cases'])} with none")
    with (out / "traceability_matrix.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    s.check((out / "traceability_matrix.csv").exists(), "traceability export written",
            str(out / "traceability_matrix.csv"))
    stages.append(s)

    # ---------------------------------------------------------------- 6 schema drift
    s = Stage(6, "schema drift")
    s.check(ws2.get("schema_version") == C.SCHEMA_VERSION, "workspace reports the contract schema version",
            f"{ws2.get('schema_version')} vs {C.SCHEMA_VERSION}")
    for name, rel, objs in (("requirement", "upstream/requirement.schema.json", reqs2),
                            ("finding", "finding.schema.json", f2),
                            ("test case", "test_case.schema.json", t2)):
        errs = [(o.get("requirement_id") or o.get("test_case_id"), schema_errors(rel, o)) for o in objs]
        bad = [(i, e) for i, e in errs if e]
        s.check(not bad, f"every {name} still matches its schema on re-read", f"{len(bad)} drifted: {bad[:2]}")
    for key in ("requirements", "findings", "test_cases", "checks", "requirement_status"):
        s.check(key in ws2, f"workspace still exposes '{key}' for the UI")
    stages.append(s)

    # ---------------------------------------------------------------- report
    total = time.perf_counter() - t0
    print()
    for st in stages:
        st.print()
    ok = all(st.passed for st in stages)
    n_pass = sum(st.passed for st in stages)
    print(f"\n{'READY' if ok else 'NOT READY'}: {n_pass}/{len(stages)} stages passed in {total:.1f} s")

    summary = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "document": doc.name, "client": args.client, "model": client.model,
        "demo_ready": ok, "stages_passed": n_pass, "stages_total": len(stages),
        "seconds_total": round(total, 2),
        "counts": {"requirements": len(reqs), "findings": len(findings), "test_cases": len(tests),
                   "llm_calls": stats.get("llm_calls", 0) + ((tg.get("stats") or {}).get("llm_calls", 0))},
        "stages": [st.to_dict() for st in stages],
    }
    (out / "demo_readiness.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out / 'demo_readiness.json'} and {out / 'traceability_matrix.csv'}")
    api.set_client_for_tests(None)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
