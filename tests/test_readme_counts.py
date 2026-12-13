"""README / AUDIT_SUMMARY test and gate counts must equal the values generated from code (Bug #17)."""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_generated_counts_are_current():
    r = subprocess.run([sys.executable, os.path.join(REPO, "src", "readme_counts.py"), "--check"],
                       cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr + "\nRun: python src/readme_counts.py --write"


def test_no_hand_written_gate_count_remains():
    """Every 'N gate comparisons' in README / AUDIT_SUMMARY must sit inside a <!--gen:gates--> marker."""
    import re
    pat = re.compile(r"\b\d+\s+(?:formal\s+)?gate\s+comparisons?\b", re.I)
    marker = re.compile(r"<!--gen:\w+-->.*?<!--/gen-->", re.S)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for rel in ("README.md", os.path.join("results", "AUDIT_SUMMARY.md")):
        text = open(os.path.join(root, rel), encoding="utf-8").read()
        bare = marker.sub("<GEN>", text)
        hits = [m.group(0) for m in pat.finditer(bare)]
        assert not hits, f"{rel}: hand-written gate count(s) {hits}; use <!--gen:gates-->"
