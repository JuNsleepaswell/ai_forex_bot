"""Study 32 (factor ETFs vs SPY): freeze test, constants, Holm thresholds.  Implementation tests follow below."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study32_factor_etfs as m  # noqa: E402

GATES_COMMIT = "b26b55f"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study32_factor_etfs.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study32_factor_etfs.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.TICKERS == ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL") and m.CASH == "BIL" and m.BENCH == "SPY"
        assert m.RULE_IDS == ("R1", "R2", "R3", "R4", "R5") and m.MULTI_MEMBERS == ("MTUM", "QUAL", "VLUE", "USMV") and m.GATES == ("G1", "G2", "G3", "G4")
        assert m.COST_PER_SIDE == {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872} and m.ANN == 12 and m.HOLDOUT_END == "2026-11"
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA, m.NW_LAGS, m.ROLLING_WINDOW) == (6, 10_000, 32, 0.05, 6, 36)
        assert m.GATES_COUNTED_IN_TALLY == 20
        assert m.EXPECTED_START == {"R1": "2013-05", "R2": "2013-08", "R3": "2013-05", "R4": "2011-11", "R5": "2013-08"}
        assert m.EXPECTED_N == {"R1": 163, "R2": 160, "R3": 163, "R4": 181, "R5": 160}

    def test_holm_thresholds_exact_values(self):
        assert m.HOLM_THRESHOLDS == (0.01, 0.0125, 0.05 / 3, 0.025, 0.05)
        assert [round(x, 4) for x in m.HOLM_THRESHOLDS] == [0.01, 0.0125, 0.0167, 0.025, 0.05]
        assert all(abs(t - m.HOLM_ALPHA / (5 - k)) < 1e-15 for k, t in enumerate(m.HOLM_THRESHOLDS))

    def test_registry_has_twenty_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 32')]
        assert len(r) == 20 and all(",1," in x for x in r)
        for rid in m.RULE_IDS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {rid} " in x and f" {g} (" in x) == 1
