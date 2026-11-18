"""Fail closed on missing documents, corrupt offsets, duplicate IDs, or changed labels.

Run from repo root: python data/segmentation_mcr4_student_b/validate.py
This validates annotations, not extraction accuracy. Ali's existing scorer computes metrics.
"""
import hashlib
import json
from pathlib import Path


def validate(folder):
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["documents"]:
        raise ValueError("empty manifest")
    ids, docs, total, traps = set(), set(), 0, 0
    for doc in manifest["documents"]:
        if doc["source_document"] in docs:
            raise ValueError("duplicate source_document")
        docs.add(doc["source_document"])
        for key in ["source_document", "gold_file"]:
            if Path(doc[key]).name != doc[key]:
                raise ValueError("manifest files must be local basenames")
        source_path, gold_path = folder/doc["source_document"], folder/doc["gold_file"]
        source = source_path.read_text(encoding="utf-8-sig")
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        if gold["source_document"] != doc["source_document"]:
            raise ValueError("gold document mismatch")
        if gold["expected_count"] != len(gold["requirements"]):
            raise ValueError("expected count mismatch")
        spans = []
        for group in ["requirements", "non_requirements"]:
            for row in gold[group]:
                start, end = row["char_start"], row["char_end"]
                if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
                    raise ValueError("invalid annotation bounds")
                if source[start:end] != row["text"]:
                    raise ValueError("verbatim span mismatch")
                if any(start < b and a < end for a,b in spans):
                    raise ValueError("overlapping annotations")
                spans.append((start,end))
                if group == "requirements":
                    gid = row["gold_id"]
                    if not isinstance(gid, str) or not gid or gid in ids:
                        raise ValueError("duplicate or invalid gold_id")
                    ids.add(gid)
                    total += 1
                else:
                    if not row["note"]:
                        raise ValueError("non-requirement needs rationale")
                    traps += 1
        for path, key in [(source_path,"source_sha256"),(gold_path,"gold_sha256")]:
            if hashlib.sha256(path.read_bytes()).hexdigest() != doc[key]:
                raise ValueError("checksum mismatch; review and explicitly re-freeze changed annotations")
    listed = {d["gold_file"] for d in manifest["documents"]}
    if listed != {p.name for p in folder.glob("*.gold.json")}:
        raise ValueError("unlisted or missing gold file")
    return {"documents": len(docs), "requirements": total, "non_requirements": traps}


if __name__ == "__main__":
    print(json.dumps(validate(Path(__file__).resolve().parent), indent=2))
