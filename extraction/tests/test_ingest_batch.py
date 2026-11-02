"""Batch ingestion: every file is logged, one bad file never stops the batch."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from specflow_extract import ingest_batch  # noqa: E402

BAD = ROOT / "tests" / "fixtures" / "batch_bad"
MESSY = ROOT / "tests" / "fixtures" / "messy"


def test_bad_files_are_logged_and_the_batch_continues(tmp_path):
    entries, summary, paths = ingest_batch.run_batch([BAD], tmp_path, run_id="t1")
    status = {Path(e["file"]).name: e["status"] for e in entries}
    assert status == {"corrupt.pdf": "failed", "empty.txt": "ok", "legacy.doc": "skipped", "notes.rtf": "skipped",
                      "ok_spec.txt": "ok", "scanned_image_only.pdf": "failed", "truncated.docx": "failed"}
    errors = {Path(e["file"]).name: e["error"] for e in entries if e["error"]}
    assert all(err["type"] == "ExtractionError" and err["message"] for err in errors.values())
    assert "OCR" in errors["scanned_image_only.pdf"]["message"]
    assert summary["attempted"] == 5 and summary["successes"] == 2 and summary["failures"] == 3
    assert summary["skipped"] == 2 and summary["total_requirements"] == 1 and summary["success_rate"] == 0.4
    assert {f["file"] for f in summary["failed_files"]} == {str(BAD / n) for n in ("corrupt.pdf", "scanned_image_only.pdf", "truncated.docx")}
    assert "no requirements found" in next(e for e in entries if e["filename"] == "empty.txt")["warnings"]

    lines = [json.loads(ln) for ln in paths["jsonl"].read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 7 and all(ln["run_id"] == "t1" for ln in lines)
    assert {"filename", "format", "pages", "requirements", "time_s", "warnings", "error"} <= set(lines[0])
    rows = list(csv.DictReader(paths["csv"].open(encoding="utf-8")))
    assert len(rows) == 7 and rows[0].keys() == set(ingest_batch.CSV_FIELDS)
    assert json.loads(paths["summary"].read_text(encoding="utf-8"))["failures"] == 3


def test_unexpected_exception_in_one_file_does_not_stop_the_batch(tmp_path, monkeypatch):
    real = ingest_batch.extract_file

    def flaky(path, *a, **kw):
        if Path(path).name == "tables.md":
            raise RuntimeError("boom")
        return real(path, *a, **kw)

    monkeypatch.setattr(ingest_batch, "extract_file", flaky)
    entries, summary, _ = ingest_batch.run_batch([MESSY], tmp_path, run_id="t2")
    bad = [e for e in entries if e["status"] == "failed"]
    assert [(e["filename"], e["error"]) for e in bad] == [("tables.md", {"type": "RuntimeError", "message": "boom"})]
    assert summary["successes"] == len(entries) - 1


def test_pages_and_time_per_page(tmp_path):
    _, summary, _ = ingest_batch.run_batch([MESSY / "pagebreaks.pdf", MESSY / "figures.pdf", MESSY / "tables.md"], tmp_path)
    assert summary["paged_files"] == 2 and summary["total_pages"] == 6
    assert summary["avg_time_per_page_s"] is not None and summary["by_format"] == {"md": 1, "pdf": 2}


def test_cli(tmp_path, capsys):
    report = tmp_path / "r.md"
    assert ingest_batch.main([str(BAD / "ok_spec.txt"), "--log-dir", str(tmp_path), "--report", str(report),
                              "--out-dir", str(tmp_path / "out")]) == 0
    assert "| Successes | 1 |" in report.read_text(encoding="utf-8")
    assert (tmp_path / "out" / "ok_spec.requirements.json").exists()
    assert ingest_batch.main([str(BAD / "corrupt.pdf"), "--log-dir", str(tmp_path)]) == 1
    assert ingest_batch.main([str(tmp_path / "missing")]) == 2
