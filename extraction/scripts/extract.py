#!/usr/bin/env python3
"""Run extraction without installing the package: python scripts/extract.py <document> [-o out.json]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specflow_extract.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
