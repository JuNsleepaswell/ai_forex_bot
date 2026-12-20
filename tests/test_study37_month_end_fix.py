"""Freeze and sanity tests for Study 37.  No FX price is read by any test here."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study37_month_end_fix as m  # noqa: E402

GATES_COMMIT = "PENDING"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        if GATES_COMMIT == "PENDING":
            pytest.skip("gates commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study37_month_end_fix.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study37_month_end_fix.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.ALPHA, m.BOOT_DRAWS, m.BOOT_SEED, m.NULL_SHUFFLES, m.NULL_SEED) == (0.05, 10_000, 37, 1000, 37)
        assert (m.MIN_MONTHS, m.MIN_OBS, m.MIN_HALF_MONTHS) == (80, 400, 40)
        assert m.GATES == ("P", "G2", "G3", "G4", "G5") and m.GATES_COUNTED_IN_TALLY == 5
        assert (m.SAMPLE_START_MONTH, m.SAMPLE_END_MONTH, m.EXPECTED_MONTHS) == ("2018-01", "2026-11", 107)
        assert (m.WINDOW_START_H, m.WINDOW_END_H, m.LONDON_MINUS_SERVER_H, m.CLOCK_RULE) == (15, 16, -2, "always_eu")

    def test_pairs_and_proxies(self):
        assert m.PAIRS == ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD") and "NZDUSD" not in m.PAIRS
        assert m.FOREIGN_PROXY == {"EURUSD": "EZU", "GBPUSD": "EWU", "USDJPY": "EWJ", "AUDUSD": "EWA", "USDCAD": "EWC"}
        assert (m.US_PROXY, m.EUR_PROXY_REPORT_ONLY, m.COMMON_FOREIGN_REPORT_ONLY) == ("SPY", "VGK", "EFA")
        assert m.PAIR_SIGN == {"EURUSD": 1, "GBPUSD": 1, "AUDUSD": 1, "USDJPY": -1, "USDCAD": -1}

    def test_five_registry_rows(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 37')]
        assert len(rows) == 5 == m.GATES_COUNTED_IN_TALLY == len(m.GATES)
        for g in m.GATES:
            assert sum(1 for r in rows if f" {g} (" in r) == 1
