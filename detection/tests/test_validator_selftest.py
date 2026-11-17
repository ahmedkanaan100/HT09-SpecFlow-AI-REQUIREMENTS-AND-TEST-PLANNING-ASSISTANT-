"""scripts/validator_selftest.py: every adversarial LLM output is rejected with the expected reason."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_validator_selftest_all_cases_pass(tmp_path):
    out = tmp_path / "selftest.csv"
    r = subprocess.run([sys.executable, str(ROOT / "scripts/validator_selftest.py"), "--out", str(out)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "21/21" in r.stdout and out.exists()
