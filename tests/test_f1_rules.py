"""Freeze and value tests for forward test F1.  No terminal, no price."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import f1_rules as r  # noqa: E402

GATES_COMMIT = "b14de4b"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        if GATES_COMMIT == "PENDING":
            pytest.skip("gates commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/f1_rules.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        new = open(os.path.join(REPO, "src", "f1_rules.py"), encoding="utf-8").read()
        assert n(cut(old)) == n(cut(new))

    def test_rules_sha_is_stable_and_matches_block(self):
        assert len(r.rules_sha()) == 64 and r.rules_sha() == r.rules_sha()
        assert r.constants_block_text().startswith(KEY) and IMPL_MARK not in r.constants_block_text()


class TestValues:
    def test_account_and_units(self):
        assert (r.SERVER, r.ACCOUNT_KIND_REQUIRED, r.LOTS, r.RISK_FRAC) == ("FusionMarkets-Demo", "DEMO", 0.01, 0.01)
        assert (r.ALLOC_TOTAL_MYR, r.ALLOC_PER_STRATEGY_MYR) == (500, 166)

    def test_s1_is_study33_c3(self):
        assert (r.ATR_BARS, r.MOMENTUM_WEEKS, r.SL_ATR_MULT, r.TP_R_MULT, r.MAX_HOLD_BARS, r.COST_BUDGET_FRAC) == (14, 12, 1.5, 2.0, 20, 0.05)
        sys.path.insert(0, os.path.join(REPO, "src"))
        import study33_swing_search as s33
        for k in ("ATR_BARS", "MOMENTUM_WEEKS", "SL_ATR_MULT", "TP_R_MULT", "MAX_HOLD_BARS", "COST_BUDGET_FRAC", "COMMISSION_USD_PER_LOT_RT"):
            assert getattr(r, k) == getattr(s33, k), k
        for p in r.S1_PAIRS:
            assert r.RT_COST_POINTS[p] == s33.RT_COST_POINTS[p] and r.POINT_SIZE[p] == s33.POINT_SIZE[p]

    def test_s2_is_study37_rule_all_five_pairs(self):
        import study37_month_end_fix as s37
        assert r.S2_PAIRS == s37.PAIRS == tuple(r.S2_PAIR_SIGN) or set(r.S2_PAIRS) == set(s37.PAIRS)
        assert r.S2_PAIR_SIGN == s37.PAIR_SIGN and r.S2_FOREIGN_PROXY == s37.FOREIGN_PROXY and r.S2_US_PROXY == s37.US_PROXY
        assert r.LONDON_MINUS_SERVER_H == s37.LONDON_MINUS_SERVER_H == -2

    def test_s3(self):
        assert r.S3_PAIR_DIRECTION == {"EURUSD": -1, "USDJPY": +1} and r.S3_HOLD_BARS == 5
        assert len(r.FOMC_DECISION_DATES) == 9 and list(r.FOMC_DECISION_DATES) == sorted(r.FOMC_DECISION_DATES)

    def test_exit_rules_and_eval(self):
        assert (r.DD_STOP_FRAC, r.NET_NEG_AFTER_TRADES, r.MAX_TEST_MONTHS) == (0.30, 50, 12)
        assert (r.ALPHA, r.BOOT_DRAWS) == (0.05, 10_000) and r.GATES == ("F1-S1", "F1-S2", "F1-S3")
        assert (r.MISSED_MIN_DAILY, r.MISSED_MIN_S2) == (60, 2) and set(r.MAGIC) == {"S1", "S2", "S3"}

    def test_registry_rows(self):
        txt = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read()
        rows = [ln for ln in txt.splitlines() if ln.startswith('"Forward test F1')]
        assert len(rows) == 3
        for g in r.GATES:
            assert any(f"src/f1_rules.py {g};" in ln for ln in rows), g


A1_COMMIT = "5e6582f"
A1_KEY, A1_END = "# AMENDMENT 1 CONSTANTS", "# END AMENDMENT 1"


class TestAmendment1:
    def test_frozen_block_still_the_gates_commit_block(self):
        import f1_pin
        assert r.rules_sha() == f1_pin.PINNED_RULES_SHA

    def test_amendment_pinned_and_outside_the_frozen_block(self):
        import f1_pin
        assert r.amendment1_sha() == f1_pin.PINNED_AMENDMENT_1_SHA
        assert "AMENDMENT 1" not in r.constants_block_text()
        assert (r.A1_ENTRY_SERVER_HOUR, r.A1_ENTRY_DELAY_S, r.A1_ENTRY_MISSED_MIN, r.A1_DATE) == (1, 20, 60, "2026-12-21")

    def test_amendment_unchanged_since_its_commit(self):
        if A1_COMMIT == "PENDING":
            pytest.skip("amendment commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{A1_COMMIT}:src/f1_rules.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(A1_KEY):s.index(A1_END)]  # noqa: E731
        new = open(os.path.join(REPO, "src", "f1_rules.py"), encoding="utf-8").read()
        assert n(cut(old)) == n(cut(new))

    def test_server_hour_1_is_0700_myt_winter_and_0600_summer(self):
        import f1_jobs as J
        import pandas as pd
        for utc, myt_h in (("2027-01-10 23:00", 7), ("2027-07-11 22:00", 6)):
            u = pd.Timestamp(utc)
            assert J.server_from_utc(u).hour == r.A1_ENTRY_SERVER_HOUR and (u + pd.Timedelta(hours=8)).hour == myt_h


A2_COMMIT = "PENDING"


class TestAmendment2:
    def test_pinned_outside_frozen_block_and_amendment_1_untouched(self):
        import f1_pin
        assert r.amendment2_sha() == f1_pin.PINNED_AMENDMENT_2_SHA and r.amendment1_sha() == f1_pin.PINNED_AMENDMENT_1_SHA and r.rules_sha() == f1_pin.PINNED_RULES_SHA
        assert "AMENDMENT 2" not in r.constants_block_text() and "AMENDMENT 2" not in r.amendment1_text()
        assert (r.A2_DATE, r.A2_S3_EXIT_SERVER_HOUR, r.A2_S3_EXIT_DELAY_S) == ("2026-12-21", 1, 20)

    def test_amendment_unchanged_since_its_commit(self):
        if A2_COMMIT == "PENDING":
            pytest.skip("amendment commit not yet pinned")
        try:
            old = subprocess.run(["git", "show", f"{A2_COMMIT}:src/f1_rules.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index("# AMENDMENT 2 CONSTANTS"):s.index("# END AMENDMENT 2")]  # noqa: E731
        new = open(os.path.join(REPO, "src", "f1_rules.py"), encoding="utf-8").read()
        assert n(cut(old)) == n(cut(new))
