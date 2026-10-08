"""specflow-extract: document -> requirement JSON.

  python -m specflow_extract spec_v1.pdf -o out/spec_v1.requirements.json
  python -m specflow_extract spec.docx --version v3 --text-out out/spec.txt
  python -m specflow_extract notes.txt --array        # bare JSON array instead of the envelope
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import ExtractionError, extract_file


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="specflow-extract", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("document", help=".pdf, .docx, .txt or .md")
    ap.add_argument("-o", "--out", help="output JSON (default: stdout)")
    ap.add_argument("--version", help="document version (default: from the file name, e.g. _v2, else v1)")
    ap.add_argument("--doc-id", help="document identity used in ids (default: file name without version suffix)")
    ap.add_argument("--text-out", help="also write the extracted document text that the offsets refer to")
    ap.add_argument("--include-text", action="store_true", help="embed the document text in the JSON")
    ap.add_argument("--array", action="store_true", help="write a bare array of records (no envelope)")
    args = ap.parse_args(argv)

    try:
        res = extract_file(args.document, version=args.version, doc_id=args.doc_id)
    except (ExtractionError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    data = res.records if args.array else res.to_dict(include_text=args.include_text)
    out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out)
    if args.text_out:
        Path(args.text_out).parent.mkdir(parents=True, exist_ok=True)
        # newline="" keeps offsets exact: no \n -> \r\n translation on Windows.
        with open(args.text_out, "w", encoding="utf-8", newline="") as fh:
            fh.write(res.document_text)
    s = res.stats
    print(f"{res.source_doc} ({res.version}): {s['requirements']} requirements from {s['requirement_sentences']} "
          f"modal sentences ({s['compound_split']} compound split, {s['list_lead_ins']} list lead-ins, "
          f"{s['informative_skipped']} notes/mentions skipped)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
