"""Validate Student D's report against the shared contracts and exact cross-links."""
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from .schemas import load_schema


def report_errors(report: dict) -> list[str]:
    schemas = [load_schema(p) for p in ("traceability_report.schema.json", "upstream/requirement.schema.json", "finding.schema.json", "test_case.schema.json")]
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas)
    errors = [e.message for e in Draft202012Validator(schemas[0], registry=registry, format_checker=FormatChecker()).iter_errors(report)]
    if errors:
        return errors
    reqs = {r["requirement_id"]: r for r in report["requirements"]}
    findings = {f["finding_id"]: f for f in report["findings"]}
    tests = {t["test_case_id"]: t for t in report["test_cases"]}
    for label, indexed in (("requirements", reqs), ("findings", findings), ("test_cases", tests)):
        if len(indexed) != len(report[label]):
            errors.append(f"duplicate IDs in {label}")
    for f in findings.values():
        rid, related = f["requirement_id"], f["related_requirement_id"]
        if rid not in reqs or (related and related not in reqs):
            errors.append(f"orphan finding: {f['finding_id']}")
        elif reqs[rid]["text"][f["evidence_char_start"]:f["evidence_char_end"]] != f["evidence_quote"]:
            errors.append(f"ungrounded evidence: {f['finding_id']}")
    for t in tests.values():
        if t["requirement_id"] not in reqs or (t["finding_id"] and t["finding_id"] not in findings):
            errors.append(f"orphan test: {t['test_case_id']}")
        elif t["finding_id"] and findings[t["finding_id"]]["requirement_id"] != t["requirement_id"]:
            errors.append(f"test owner differs from finding owner: {t['test_case_id']}")
    rows = report["traceability"]
    if len(rows) != len(reqs) or {r["requirement_id"] for r in rows} != set(reqs):
        errors.append("traceability must contain every requirement exactly once")
    for row in rows:
        rid = row["requirement_id"]
        fs = {f["finding_id"] for f in findings.values() if rid in (f["requirement_id"], f["related_requirement_id"])}
        ts = {t["test_case_id"] for t in tests.values() if t["requirement_id"] == rid or t["finding_id"] in fs}
        eligible = {tid for tid in ts if tests[tid]["status"] != "not_accepted" and findings.get(tests[tid]["finding_id"], {}).get("status") != "not_accepted"}
        if set(row["finding_ids"]) != fs or set(row["test_case_ids"]) != ts or set(row["eligible_test_case_ids"]) != eligible:
            errors.append(f"incorrect traceability links: {rid}")
    run = report["provenance"]["detection"]
    expected_mode = "not_run" if not run else "offline_mock" if run.get("is_mock") else "live_model"
    if report["provenance"]["validation_mode"] != expected_mode:
        errors.append("analysis provenance disagrees with detection run")
    return errors
