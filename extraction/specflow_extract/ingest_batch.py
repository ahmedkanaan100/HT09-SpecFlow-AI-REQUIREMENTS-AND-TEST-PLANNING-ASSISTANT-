"""Batch ingestion: extract every supported file under one or more folders; one bad file never stops the batch.

  python -m specflow_extract.ingest_batch data/samples/
  python -m specflow_extract.ingest_batch extraction/samples docs --recursive --out-dir out/requirements
  python -m specflow_extract.ingest_batch tests/fixtures/batch_bad --report reports/batch.md

Writes to --log-dir (default logs/ingestion/):
  <run_id>.jsonl         one JSON object per file (filename, format, pages, requirements, time, warnings, error)
  <run_id>.csv           the same, flattened, for spreadsheets
  <run_id>_summary.json  totals: files, successes, failures, skipped, average time per page, requirements
Files with other extensions are logged as `skipped` (not failures). Exit code: 0 if at least one file was
ingested or nothing was attempted, 1 if every attempted file failed.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import EXTRACTOR_VERSION, extract_file
from .readers import SUPPORTED

CSV_FIELDS = ["file", "format", "status", "pages", "requirements", "time_s", "size_bytes", "doc_id", "version",
              "warnings", "error_type", "error_message"]


class _Collect(logging.Handler):
    """Collects library warnings (pypdf logs malformed-PDF problems instead of raising)."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(f"{record.name}: {record.getMessage()}")


def find_files(paths: list[str | Path], recursive: bool = False) -> list[Path]:
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            out += sorted(f for f in it if f.is_file() and not f.name.startswith("."))
        elif p.exists():
            out.append(p)
        else:
            raise FileNotFoundError(f"no such file or folder: {p}")
    return out


def ingest_one(path: Path, out_dir: Path | None = None) -> dict:
    """Extract one file. Never raises: failures are returned as a log entry with status 'failed'."""
    ext = path.suffix.lower()
    entry = {"file": str(path), "filename": path.name, "format": ext.lstrip(".") or None, "status": None,
             "pages": None, "requirements": 0, "time_s": 0.0, "size_bytes": None, "doc_id": None, "version": None,
             "warnings": [], "error": None}
    try:
        entry["size_bytes"] = path.stat().st_size
    except OSError:
        pass
    if ext not in SUPPORTED:
        entry["status"] = "skipped"
        entry["warnings"].append(f"unsupported extension {ext or '(none)'}" +
                                 ("; save legacy .doc as .docx" if ext == ".doc" else ""))
        return entry
    handler = _Collect()
    log = logging.getLogger("pypdf")
    log.addHandler(handler)
    t0 = time.perf_counter()
    try:
        res = extract_file(path)
        entry.update(status="ok", pages=res.stats.get("pages"), requirements=len(res.records), doc_id=res.doc_id,
                     version=res.version)
        entry["warnings"] += res.warnings
        if not res.records:
            entry["warnings"].append("no requirements found")
        if res.stats.get("captions_skipped"):
            entry["warnings"].append(f"{res.stats['captions_skipped']} caption(s) with a modal verb skipped")
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{path.stem}.requirements.json").write_text(
                json.dumps(res.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - one bad file must not stop the batch
        entry.update(status="failed", error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        entry["time_s"] = round(time.perf_counter() - t0, 4)
        log.removeHandler(handler)
    entry["warnings"] += handler.messages
    return entry


def summarize(entries: list[dict], run_id: str, started: str) -> dict:
    ok = [e for e in entries if e["status"] == "ok"]
    failed = [e for e in entries if e["status"] == "failed"]
    attempted = ok + failed
    paged = [e for e in ok if e["pages"]]
    pages = sum(e["pages"] for e in paged)
    return {
        "run_id": run_id, "started_at": started, "extractor_version": EXTRACTOR_VERSION,
        "total_files": len(entries), "attempted": len(attempted), "successes": len(ok), "failures": len(failed),
        "skipped": len(entries) - len(attempted),
        "success_rate": round(len(ok) / len(attempted), 3) if attempted else None,
        "total_requirements": sum(e["requirements"] for e in ok),
        "total_time_s": round(sum(e["time_s"] for e in entries), 4),
        "avg_time_per_file_s": round(sum(e["time_s"] for e in attempted) / len(attempted), 4) if attempted else None,
        # Only formats with real pages count (PDF; DOCX with Word page marks; TXT with form feeds).
        "paged_files": len(paged), "total_pages": pages,
        "avg_time_per_page_s": round(sum(e["time_s"] for e in paged) / pages, 4) if pages else None,
        "by_format": {fmt: sum(1 for e in attempted if e["format"] == fmt) for fmt in sorted({e["format"] for e in attempted})},
        "files_with_warnings": sum(1 for e in ok if e["warnings"]),
        "failed_files": [{"file": e["file"], "error_type": e["error"]["type"], "message": e["error"]["message"]} for e in failed],
        "skipped_files": [{"file": e["file"], "reason": "; ".join(e["warnings"])} for e in entries if e["status"] == "skipped"],
    }


def write_logs(entries: list[dict], summary: dict, log_dir: Path) -> dict[str, Path]:
    log_dir.mkdir(parents=True, exist_ok=True)
    rid = summary["run_id"]
    paths = {"jsonl": log_dir / f"{rid}.jsonl", "csv": log_dir / f"{rid}.csv", "summary": log_dir / f"{rid}_summary.json"}
    with open(paths["jsonl"], "w", encoding="utf-8", newline="\n") as fh:
        for e in entries:
            fh.write(json.dumps({"run_id": rid, **e}, ensure_ascii=False) + "\n")
    with open(paths["csv"], "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for e in entries:
            w.writerow({**{k: e.get(k) for k in CSV_FIELDS if k in e}, "warnings": " | ".join(e["warnings"]),
                        "error_type": (e["error"] or {}).get("type"), "error_message": (e["error"] or {}).get("message")})
    paths["summary"].write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return paths


def markdown_table(entries: list[dict], summary: dict) -> str:
    s = summary
    lines = [
        f"Run `{s['run_id']}` ({s['started_at']}, {s['extractor_version']})", "",
        "| Metric | Value |", "|---|---|",
        f"| Files found | {s['total_files']} |", f"| Attempted (supported formats) | {s['attempted']} |",
        f"| Successes | {s['successes']} |", f"| Failures | {s['failures']} |", f"| Skipped (unsupported) | {s['skipped']} |",
        f"| Success rate | {'n/a' if s['success_rate'] is None else f'{s['success_rate']:.0%}'} |",
        f"| Requirements extracted | {s['total_requirements']} |",
        f"| Pages (paged formats) | {s['total_pages']} in {s['paged_files']} files |",
        f"| Avg time per page | {'n/a' if s['avg_time_per_page_s'] is None else f'{s['avg_time_per_page_s'] * 1000:.1f} ms'} |",
        f"| Avg time per file | {'n/a' if s['avg_time_per_file_s'] is None else f'{s['avg_time_per_file_s'] * 1000:.1f} ms'} |",
        "", "| File | Format | Status | Pages | Reqs | Time (ms) | Warnings / error |", "|---|---|---|---|---|---|---|",
    ]
    for e in entries:
        note = f"**{e['error']['type']}**: {e['error']['message']}" if e["error"] else "; ".join(e["warnings"])
        lines.append(f"| `{e['file']}` | {e['format']} | {e['status']} | {e['pages'] if e['pages'] is not None else '-'} "
                     f"| {e['requirements']} | {e['time_s'] * 1000:.1f} | {note.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def run_batch(paths: list[str | Path], log_dir: Path = Path("logs/ingestion"), recursive: bool = False,
              out_dir: Path | None = None, run_id: str | None = None) -> tuple[list[dict], dict, dict[str, Path]]:
    started = datetime.now(timezone.utc)
    run_id = run_id or "batch_" + started.strftime("%Y%m%dT%H%M%SZ")
    entries = [ingest_one(f, out_dir) for f in find_files(paths, recursive)]
    summary = summarize(entries, run_id, started.isoformat(timespec="seconds"))
    return entries, summary, write_logs(entries, summary, Path(log_dir))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m specflow_extract.ingest_batch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="folders (every file inside) and/or individual files")
    ap.add_argument("--recursive", "-r", action="store_true", help="also walk sub-folders")
    ap.add_argument("--log-dir", default="logs/ingestion", help="where the JSONL/CSV/summary logs go")
    ap.add_argument("--out-dir", help="also write <name>.requirements.json per ingested file here")
    ap.add_argument("--run-id", help="name of this run (default: batch_<UTC timestamp>)")
    ap.add_argument("--report", help="also write a Markdown summary table to this file")
    args = ap.parse_args(argv)
    try:
        entries, summary, paths = run_batch(args.paths, Path(args.log_dir), args.recursive,
                                            Path(args.out_dir) if args.out_dir else None, args.run_id)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    table = markdown_table(entries, summary)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(table, encoding="utf-8")
    for e in entries:
        mark = {"ok": "ok  ", "failed": "FAIL", "skipped": "skip"}[e["status"]]
        detail = f"{e['error']['type']}: {e['error']['message']}" if e["error"] else "; ".join(e["warnings"])
        print(f"{mark} {e['file']}  pages={e['pages']} reqs={e['requirements']} {e['time_s'] * 1000:.0f} ms  {detail}",
              file=sys.stderr)
    s = summary
    print(f"\n{s['successes']}/{s['attempted']} files ingested, {s['failures']} failed, {s['skipped']} skipped; "
          f"{s['total_requirements']} requirements; avg {s['avg_time_per_page_s']} s/page. Logs: {paths['jsonl']}",
          file=sys.stderr)
    return 1 if s["attempted"] and not s["successes"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
