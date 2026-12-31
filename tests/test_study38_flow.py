"""Freeze and sanity tests for Study 38.  No FX price of any sample window is read by any test here."""
import hashlib
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study38_flow as m  # noqa: E402

GATES_COMMIT = "cce1836"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        if GATES_COMMIT == "PENDING":
            pytest.skip("gates commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study38_flow.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study38_flow.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.ALPHA, m.BOOT_DRAWS, m.BOOT_SEED, m.NULL_DRAWS, m.NULL_SEED, m.STRESS_MULT) == (0.05, 10_000, 38, 1000, 38, 2.0)
        assert (m.MIN_TRADES, m.MIN_HALF_TRADES) == (100, 30)
        assert m.HYPOTHESES == ("A1", "A2", "B_short", "B_long", "C") and m.GATES == ("G1", "G2", "G3", "G4")
        assert m.GATES_COUNTED_IN_TALLY == len(m.HYPOTHESES) * len(m.GATES) == 20
        assert m.QUOTE_JPY == ("USDJPY",)
        assert (m.COMMISSION_USD_PER_LOT_RT, m.SPREAD_POINTS) == (4.00, {"EURUSD": 1.00, "GBPUSD": 1.87, "USDJPY": 1.33})
        assert (m.ECB_MIN_HIT, m.ECB_SHIFT_MIN_GAP, m.ECB_MIN_HIT_JPY) == (0.95, 0.20, 0.90)
        assert (m.CLOCK_RULE, m.LONDON_MINUS_SERVER_H) == ("london_plus_2", -2)

    def test_twenty_registry_rows(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 38') and not ln.startswith('"Study 38 holdout')]
        assert len(rows) == 20 == m.GATES_COUNTED_IN_TALLY
        for h in m.HYPOTHESES:
            for g in m.GATES:
                assert sum(1 for r in rows if f" {h} {g} (" in r) == 1, (h, g)

    def test_amendment_1_is_recorded_outside_the_block(self):
        assert len(m.AMENDMENTS) == 1 and "post-result" in m.AMENDMENTS[0][1] and "pooled" in m.AMENDMENTS[0][1]

    def test_data_pins_match_files_if_present(self):
        d = os.environ.get("AI_FOREX_SHARING_DIR", m.SHARING_DIR)
        for name, (size, sha) in m.DATA_PINS.items():
            p = os.path.join(d, name)
            if not os.path.exists(p):
                pytest.skip("sharing folder not present")
            assert os.path.getsize(p) == size and hashlib.sha256(open(p, "rb").read()).hexdigest() == sha, name
