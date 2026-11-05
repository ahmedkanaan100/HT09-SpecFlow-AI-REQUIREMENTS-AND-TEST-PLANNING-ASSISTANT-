"""Week 9: the cross-module schema check (scripts/check_contract.py) must pass - no format drift."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_contract_check_passes():
    # The script puts detection/ on sys.path itself; it only needs detection's dependencies installed.
    pytest.importorskip("fastapi")
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_contract.py")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
