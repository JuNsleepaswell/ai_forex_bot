"""Study 31 (published monthly rules): freeze test and constants.  Implementation tests follow below."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study31_published_rules as m  # noqa: E402

GATES_COMMIT = "89c6a63"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study31_published_rules.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study31_published_rules.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.TICKERS == ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL") and m.CASH == "BIL"
        assert m.R2_ASSETS == ("SPY", "EFA", "IEF", "VNQ", "GSG") and (m.R3_US, m.R3_FOREIGN, m.R3_BOND) == ("SPY", "ACWX", "AGG")
        assert (m.SMA_MONTHS, m.GEM_LOOKBACK, m.ANN) == (10, 12, 12)
        assert m.HOLDOUT_START == {"R1": "2007-07", "R2": "2007-07", "R3": "2015-01"} and m.HOLDOUT_END == "2026-11"
        assert m.COST_PER_SIDE == {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA) == (6, 10_000, 31, 0.05)
        assert (m.G2_DD_RATIO, m.G3_CAGR_RATIO, m.NULL_MIN_OFFSET, m.NULL_PERCENTILE) == (0.60, 0.75, 24, 95)
        assert m.GATES == ("G1", "G2", "G3", "G4", "G5", "G6") and m.GATES_COUNTED_IN_TALLY == 18

    def test_registry_has_eighteen_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 31')]
        assert len(r) == 18 and all(",1," in x for x in r)
        for rid in m.RULE_IDS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {rid} " in x and f" {g} (" in x) == 1
