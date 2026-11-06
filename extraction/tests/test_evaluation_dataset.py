"""Week 8/9: dataset-level segmentation scoring (scripts/evaluate.py --dataset)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT.parent / "docs"


def test_dataset_scoring_strict_lenient_and_skips(tmp_path):
    ds = tmp_path / "eval_set"
    ds.mkdir()
    shutil.copy(DOCS / "sample_srs.txt", ds)
    shutil.copy(DOCS / "gold_set.json", ds / "sample_srs.gold.json")
    # Second document: one gold boundary deliberately shorter than what the extractor finds (lenient, not strict).
    text = "1 Logging\nThe controller shall log every badge read.\nThe controller must keep logs for 30 days.\n"
    (ds / "logging.txt").write_text(text, encoding="utf-8", newline="\n")
    s1 = text.index("The controller shall")
    s2 = text.index("The controller must")
    (ds / "logging.gold.json").write_text(json.dumps({"source_document": "logging.txt", "requirements": [
        {"gold_id": "L1", "text": "The controller shall log every badge read.", "char_start": s1, "char_end": s1 + 42},
        {"gold_id": "L2", "text": "The controller must keep logs", "char_start": s2, "char_end": s2 + 29},
    ]}), encoding="utf-8")
    (ds / "missing.gold.json").write_text(json.dumps({"source_document": "nope.pdf", "requirements": []}))
    (ds / "manifest.json").write_text(json.dumps({"note": "not a gold file"}))
    out = tmp_path / "rep.json"
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "evaluate.py"), "--dataset", str(ds), "--out", str(out), "-q"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    rep = json.loads(out.read_text(encoding="utf-8"))
    s = rep["summary"]
    assert s["documents"] == 2 and s["gold"] == 14 and s["predicted"] == 14
    assert s["correct"] == 13 and s["wrong_boundary"] == 1 and s["lenient"] == 14
    assert s["strict"]["f1"] == round(13 / 14, 3) and s["lenient_iou_0_5"]["f1"] == 1.0
    assert len(rep["skipped"]) == 1 and "nope.pdf" in rep["skipped"][0]
