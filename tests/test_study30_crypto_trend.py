"""Study 30 (crypto trend): freeze test and constants.  Implementation tests are added with the implementation commit."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study30_crypto_trend as m  # noqa: E402

GATES_COMMIT = "5938191"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study30_crypto_trend.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study30_crypto_trend.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.ASSETS == ("BTCUSDT", "ETHUSDT") and m.GATES == ("G1", "G2", "G3", "G4", "G5", "G6") and m.GATES_COUNTED_IN_TALLY == 12
        assert m.DEV == ("2017-08-17", "2021-12-31") and m.HOLDOUT == ("2022-01-01", "2026-11-30") and m.ANN_DAYS == 365
        assert m.COST_PER_SIDE == {"BASE": 0.005, "CHEAP": 0.002, "STRESS": 0.01}
        assert m.RULES == (("SMA", 20), ("SMA", 50), ("SMA", 100), ("TSMOM", 20), ("TSMOM", 50), ("TSMOM", 100))
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA) == (20, 10_000, 30, 0.05)
        assert (m.G2_DD_RATIO, m.G3_CAGR_RATIO, m.NULL_MIN_OFFSET, m.NULL_PERCENTILE) == (0.60, 0.50, 180, 95)

    def test_registry_has_twelve_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 30')]
        assert len(r) == 12 and all(",1," in x for x in r)
        for a in m.ASSETS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {a} {g} " in x) == 1
