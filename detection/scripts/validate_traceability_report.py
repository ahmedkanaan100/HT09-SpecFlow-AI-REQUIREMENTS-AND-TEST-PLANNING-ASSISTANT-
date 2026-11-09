#!/usr/bin/env python3
"""Validate a browser-exported report, including evidence grounding and traceability links."""
import _bootstrap  # noqa: F401
import argparse
import json
from pathlib import Path
from specflow_detect.traceability import report_errors

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    data = json.loads(args.report.read_text(encoding="utf-8"))
    errors = report_errors(data)
    if errors:
        print("\n".join(errors))
        raise SystemExit(1)
    print(f"VALID: {len(data['requirements'])} requirements, {len(data['findings'])} findings, {len(data['test_cases'])} tests; {data['provenance']['validation_mode']}; all contracts, evidence spans and traceability links verified")
