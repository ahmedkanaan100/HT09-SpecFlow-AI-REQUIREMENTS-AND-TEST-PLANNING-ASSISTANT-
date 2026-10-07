#!/usr/bin/env python3
"""Regenerate stub files other students can build against, plus a CSV copy of the hand-tagged set.

  stubs/extraction_output_stub.json  - Ali Aljasim's output format (replace with A's real output)
  stubs/candidate_pairs_stub.json    - Khalid Kanaan's output format (replace with B's real output)
  data/week3_hand_tagged_set.csv     - opens in Excel/Sheets for the team-sync reconciliation
"""
import _bootstrap  # noqa: F401

import json
from pathlib import Path

from specflow_detect.evaluation import load_gold, requirement_records, write_gold_csv

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
    (ROOT / "stubs").mkdir(exist_ok=True)
    (ROOT / "stubs/extraction_output_stub.json").write_text(
        json.dumps(requirement_records(gold), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (ROOT / "stubs/candidate_pairs_stub.json").write_text(
        json.dumps(gold["candidate_pairs"], indent=2) + "\n", encoding="utf-8"
    )
    write_gold_csv(gold, ROOT / "data/week3_hand_tagged_set.csv")
    print("wrote stubs/extraction_output_stub.json, stubs/candidate_pairs_stub.json, data/week3_hand_tagged_set.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
