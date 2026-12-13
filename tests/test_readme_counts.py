"""README / AUDIT_SUMMARY test and gate counts must equal the values generated from code (Bug #17)."""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_generated_counts_are_current():
    r = subprocess.run([sys.executable, os.path.join(REPO, "src", "readme_counts.py"), "--check"],
                       cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr + "\nRun: python src/readme_counts.py --write"
