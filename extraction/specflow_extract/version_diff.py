"""Compare two versions of one document: which requirements are unchanged, modified, added or removed.

  python -m specflow_extract.version_diff spec_v1.pdf spec_v2.pdf
  python -m specflow_extract.version_diff v1.requirements.json spec_v2.docx --json out/diff.json \\
      --records-out out/spec_v2.requirements.json --ledger out/spec.ids.json
  python -m specflow_extract.version_diff spec_v1.pdf spec_v2.pdf --db detection/output/specflow_findings.db \\
      --handoff-out out/version_handoff.json
  python -m specflow_extract.version_diff a_v1.txt a_v2.txt --expect a.expected.json --markdown

Inputs are documents (.pdf/.docx/.txt/.md) or extraction JSON (envelope or bare array). Use the previous run's
--records-out as OLD next time, so carried-over ids keep being carried over.

Both sides must be the same document: the same doc_id (from a 'Document: <id>' line, else the file name without
its version suffix). Otherwise pass --doc-id (re-extracts both documents under that id) or --same-document.
Exit codes: 0 ok, 2 bad input / different documents, 3 --expect accuracy below --min-accuracy.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import textwrap
from pathlib import Path

from . import ExtractionError, extract_file
from .versioning import ADDED, MODIFIED, REMOVED, UNCHANGED, IdLedger, MatchConfig, diff_versions, flag_affected


def load_requirements(path: str | Path, doc_id: str | None = None) -> tuple[list[dict], dict]:
    """(records, meta). meta: source_doc, doc_id, version."""
    p = Path(path)
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        recs = data if isinstance(data, list) else data.get("requirements", [])
        meta = {} if isinstance(data, list) else {k: data.get(k) for k in ("source_doc", "doc_id", "version")}
        meta.setdefault("doc_id", None)
        meta["doc_id"] = meta.get("doc_id") or next((r.get("doc_id") for r in recs if r.get("doc_id")), None)
        meta["version"] = meta.get("version") or next((r.get("version") for r in recs if r.get("version")), None)
        meta["source_doc"] = meta.get("source_doc") or next((r.get("source_doc") for r in recs if r.get("source_doc")), p.name)
        return recs, meta
    res = extract_file(p, doc_id=doc_id)
    return res.records, {"source_doc": res.source_doc, "doc_id": res.doc_id, "version": res.version}


def load_reviews(findings: str | None = None, tests: str | None = None, db: str | None = None) -> tuple[list[dict], list[dict]]:
    """Findings and test cases from detection's JSON exports (output/findings.json, output/test_cases.json, or
    bare arrays) and/or its SQLite file, opened read-only (this tool never writes to the reviewer's database)."""
    fs, ts = [], []
    if findings:
        data = json.loads(Path(findings).read_text(encoding="utf-8"))
        fs += data if isinstance(data, list) else data.get("findings", [])
    if tests:
        data = json.loads(Path(tests).read_text(encoding="utf-8"))
        ts += data if isinstance(data, list) else data.get("test_cases", [])
    if db:
        con = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            fs += [dict(r) for r in con.execute("SELECT finding_id, requirement_id, related_requirement_id, issue_type, status FROM findings")]
            ts += [dict(r) for r in con.execute("SELECT test_case_id, requirement_id, finding_id, title, status FROM test_cases")]
        finally:
            con.close()
    return fs, ts


def similarity_from_name(name: str):
    """'lexical' (default) or 'khalid' (Khalid Kanaan's specflow_detect.candidate_detection.similarity_score, used
    only if that package is importable - no hard dependency)."""
    if name == "khalid":
        try:
            from specflow_detect.candidate_detection import similarity_score
            return similarity_score
        except ImportError:
            print("warning: specflow_detect is not installed; using the built-in lexical similarity", file=sys.stderr)
    return None


def _clip(s: str | None, width: int) -> str:
    if s is None:
        return "-"
    s = " ".join(s.split())
    return s if len(s) <= width else s[:width - 1] + "…"


def text_table(changes: list[dict], width: int = 48) -> str:
    rows = [("ID", "CHANGE", "SIM", "OLD TEXT", "NEW TEXT")]
    for c in changes:
        kind = c["change_type"] + ("*" if c["low_confidence"] else "") + (" (moved)" if c["moved"] else "")
        sim = "-" if c["similarity"] is None else f"{c['similarity']:.2f}"
        rows.append((c["requirement_id"], kind, sim, _clip(c["old_text"], width), _clip(c["new_text"], width)))
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    out = ["  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip() for r in rows]
    out.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(out) + "\n* low confidence (similarity below the match threshold)\n"


def markdown_table(changes: list[dict], verdicts: dict[int, str] | None = None) -> str:
    out = ["| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |",
           "|---|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(changes, start=1):
        kind = c["change_type"] + (" (low conf.)" if c["low_confidence"] else "") + (" (moved)" if c["moved"] else "")
        sim = "-" if c["similarity"] is None else f"{c['similarity']:.2f}"
        cells = [str(i), f"`{c['requirement_id']}`", kind, c["match_method"] or "-", sim,
                 _clip(c["old_text"], 90), _clip(c["new_text"], 90), (verdicts or {}).get(i, ""), ""]
        out.append("| " + " | ".join(x.replace("|", "/") for x in cells) + " |")
    return "\n".join(out) + "\n"


def score(changes: list[dict], expected: list[dict]) -> dict:
    """Match accuracy against a hand-written key: [{old, new, change, moved?}] with normalized texts (null for
    added/removed). A key row is correct when the diff has the same old->new pairing with the same change type
    (and the same `moved`, when the key states it)."""
    def k(t):
        return " ".join(t.split()) if t else None
    got = {(k(c["old_text"]), k(c["new_text"])): c for c in changes}
    rows, correct = [], 0
    for e in expected:
        c = got.get((k(e.get("old")), k(e.get("new"))))
        ok = c is not None and c["change_type"] == e["change"] and ("moved" not in e or c["moved"] == e["moved"])
        correct += ok
        rows.append({**e, "ok": ok, "got": None if c is None else c["change_type"] + (" (moved)" if c["moved"] else "")})
    # diff rows that pair texts the key does not mention are errors too
    keyed = {(k(e.get("old")), k(e.get("new"))) for e in expected}
    extra = [c for pair, c in got.items() if pair not in keyed]
    verdict_by_row = {}
    for i, c in enumerate(changes, start=1):
        pair = (k(c["old_text"]), k(c["new_text"]))
        e = next((r for r in rows if (k(r.get("old")), k(r.get("new"))) == pair), None)
        verdict_by_row[i] = ("correct" if e["ok"] else f"incorrect (expected {e['change']})") if e else "incorrect (not in key)"
    total = len(expected) + len(extra)
    return {"expected_rows": len(expected), "correct": correct, "extra_rows": len(extra),
            "accuracy": round(correct / total, 3) if total else 1.0, "rows": rows, "verdicts": verdict_by_row}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m specflow_extract.version_diff", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", help="old version: document or extraction JSON")
    ap.add_argument("new", help="new version: document or extraction JSON")
    ap.add_argument("--doc-id", help="treat both as this document (re-extracts documents under this id)")
    ap.add_argument("--same-document", action="store_true", help="skip the doc_id identity check")
    ap.add_argument("--match-threshold", type=float, default=MatchConfig.match_threshold)
    ap.add_argument("--low-threshold", type=float, default=MatchConfig.low_threshold)
    ap.add_argument("--anchor-threshold", type=float, default=MatchConfig.anchor_threshold)
    ap.add_argument("--similarity", choices=["lexical", "khalid"], default="lexical")
    ap.add_argument("--ledger", help="id ledger JSON for this document (read, updated, written back)")
    ap.add_argument("--json", dest="json_out", help="write the version diff JSON here")
    ap.add_argument("--records-out", help="write the new version's records (ids carried over) here")
    ap.add_argument("--findings", help="detection findings JSON (output/findings.json or an array)")
    ap.add_argument("--tests", help="detection test cases JSON (output/test_cases.json or an array)")
    ap.add_argument("--db", help="detection SQLite file (read-only)")
    ap.add_argument("--handoff-out", help="write the needs-review handoff JSON for traceability here")
    ap.add_argument("--expect", help="answer key JSON for a spot check; prints the match accuracy")
    ap.add_argument("--min-accuracy", type=float, default=0.0, help="with --expect: exit 3 below this accuracy")
    ap.add_argument("--markdown", action="store_true", help="print a Markdown table (with a verdict column)")
    ap.add_argument("--width", type=int, default=48, help="text column width in the plain table")
    args = ap.parse_args(argv)

    try:
        old, old_meta = load_requirements(args.old, args.doc_id)
        new, new_meta = load_requirements(args.new, args.doc_id)
    except (ExtractionError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.doc_id is None and not args.same_document and old_meta["doc_id"] != new_meta["doc_id"]:
        print(f"error: these look like different documents (doc_id {old_meta['doc_id']!r} vs {new_meta['doc_id']!r}). "
              "Pass --doc-id <id> or --same-document if the new file is a revision of the old one.", file=sys.stderr)
        return 2

    cfg = MatchConfig(args.match_threshold, args.low_threshold, args.anchor_threshold, similarity_from_name(args.similarity))
    ledger = IdLedger.load(args.ledger) if args.ledger else None
    if ledger is None:
        print("note: no --ledger; only ids present in the old version are protected from reuse", file=sys.stderr)
    diff = diff_versions(old, new, cfg, ledger, old_meta["version"], new_meta["version"])
    if args.ledger:
        ledger.save(args.ledger)

    expected = json.loads(Path(args.expect).read_text(encoding="utf-8")) if args.expect else None
    sc = score(diff.changes, expected["rows"] if isinstance(expected, dict) else expected) if expected else None
    s = diff.summary
    head = (f"{old_meta['source_doc']} ({diff.old_version}) -> {new_meta['source_doc']} ({diff.new_version}), "
            f"doc_id {diff.doc_id}: {s[UNCHANGED]} unchanged, {s[MODIFIED]} modified ({s['low_confidence']} low confidence), "
            f"{s[ADDED]} added, {s[REMOVED]} removed, {s['moved']} moved")
    if args.markdown:
        print(f"{head}\n\n" + markdown_table(diff.changes, sc["verdicts"] if sc else None))
    else:
        print(head + "\n\n" + text_table(diff.changes, args.width))
    if sc:
        print(f"Match accuracy vs {args.expect}: {sc['correct']}/{sc['expected_rows'] + sc['extra_rows']} = {sc['accuracy']:.1%}")
        for r in sc["rows"]:
            if not r["ok"]:
                print("  wrong: " + textwrap.shorten(f"expected {r['change']} for {r.get('old')!r} -> {r.get('new')!r}, got {r['got']}", 160))

    def write(path, data):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.json_out:
        write(args.json_out, diff.to_dict())
    if args.records_out:
        write(args.records_out, {"source_doc": new_meta["source_doc"], "doc_id": diff.doc_id, "version": diff.new_version,
                                 "requirements": diff.records})
    if args.findings or args.tests or args.db or args.handoff_out:
        fs, ts = load_reviews(args.findings, args.tests, args.db)
        handoff = flag_affected(diff, fs, ts)
        hs = handoff["summary"]
        print(f"needs review: {hs['flagged_findings']} finding(s), {hs['flagged_test_cases']} test case(s) "
              f"({hs['flagged_approved_test_cases']} approved) linked to {hs['changed_requirements']} changed requirement(s)",
              file=sys.stderr)
        if args.handoff_out:
            write(args.handoff_out, handoff)
    if sc and sc["accuracy"] < args.min_accuracy:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
