"""Freeze and sanity tests for Study 35 (constants and gates only at this stage).  No label and no price is read by any test."""
import csv
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study35_cb_llm as m  # noqa: E402

GATES_COMMIT = "dca5e51"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestFreeze:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study35_cb_llm.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study35_cb_llm.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_requested_values(self):
        assert (m.MIN_TRADES, m.ALPHA, m.BOOT_SEED, m.NULL_SHUFFLES, m.HORIZONS, m.TEMPERATURE, m.RUNS_PER_EVENT) == (60, 0.05, 35, 1000, (1, 5), 0.0, 1)
        assert m.SCORE_FROM == "2024-04-01" and m.LABELS_PRIMARY == ("hawkish", "dovish") and m.LABELS_REPORT == ("hawkish", "neutral", "dovish")
        assert m.MODEL_SHA256.startswith("6c1a2b41") and m.GATES == ("G1", "G2", "G3", "G4")

    def test_six_banks_all_meet_the_event_minimum(self):
        assert set(m.BANKS) == set(m.PAIR) == set(m.SIGN) == set(m.EXPECTED_SCORED_EVENTS) and "RBNZ" not in m.BANKS
        assert all(v >= m.MIN_BANK_EVENTS for v in m.EXPECTED_SCORED_EVENTS.values()) and sum(m.EXPECTED_SCORED_EVENTS.values()) == 126

    def test_event_counts_match_the_indices(self):
        ev = list(csv.DictReader(open(os.path.join(REPO, "results", "study35", "events_index.csv"), encoding="utf-8")))
        man = [r for r in csv.DictReader(open(os.path.join(REPO, "results", "study35", "manual_index.csv"), encoding="utf-8")) if r["status"] == "ok"]
        for b, n in m.EXPECTED_SCORED_EVENTS.items():
            rows = [r for r in ev + man if r["bank"] == b and m.SCORE_FROM <= r["date"] <= m.SCORE_TO]
            assert len(rows) == n, b

    def test_leak_buffer_after_cutoff(self):
        assert m.SCORE_FROM > m.MODEL_CUTOFF and m.SCORE_FROM == "2024-04-01"

    def test_eight_registry_rows_and_tally(self):
        raw = open(os.path.join(REPO, "results", "gate_registry.csv"), "rb").read().decode("utf-8")
        rows = [ln for ln in raw.split("\r\n") if ln.startswith('"Study 35')]
        assert len(rows) == 8 == m.GATES_COUNTED_IN_TALLY and len(m.GATES) * len(m.HORIZONS) == 8
        for h in m.HORIZONS:
            for g in m.GATES:
                assert sum(1 for r in rows if f" {g} at {h}-day hold" in r) == 1

    def test_signs_follow_the_pair_convention(self):
        assert m.SIGN["Fed"] == -1 and m.SIGN["BoJ"] == -1 and m.SIGN["BoC"] == -1 and m.SIGN["ECB"] == m.SIGN["BoE"] == m.SIGN["RBA"] == 1


class TestEngine:
    """Toy hand-computed trades.  No market data is read."""
    import numpy as _np
    DATES = ["2024-05-01", "2024-05-02", "2024-05-03", "2024-05-06", "2024-05-07", "2024-05-08", "2024-05-09", "2024-05-10"]   # Wed Thu Fri Mon Tue Wed Thu Fri
    OPENS = [1.0850, 1.0800, 1.0750, 1.0700, 1.0720, 1.0760, 1.0790, 1.0810]

    def test_direction_sign_flips(self):
        assert [m.direction(b, "hawkish") for b in m.BANKS] == [-1, 1, 1, -1, 1, -1]      # Fed, ECB, BoE, BoJ, RBA, BoC
        assert [m.direction(b, "dovish") for b in m.BANKS] == [1, -1, -1, 1, -1, 1]
        assert m.direction("ECB", "Hawkish") == 1

    def test_entry_is_next_bar_after_decision_date(self):
        assert m.locate(self.DATES, "2024-05-01", 1) == (1, 2)            # decided on Wed -> entry Thu, exit Fri
        assert m.locate(self.DATES, "2024-05-01", 5) == (1, 6)            # 5th bar after entry
        assert m.locate(self.DATES, "2024-04-30", 1) == (0, 1)

    def test_weekend_fall_through(self):
        assert m.locate(self.DATES, "2024-05-03", 1) == (3, 4)            # decision Friday -> entry Monday
        assert m.locate(self.DATES, "2024-05-04", 1) == (3, 4)            # decision on a Saturday (no bar) -> Monday as well

    def test_not_enough_data_returns_none(self):
        assert m.locate(self.DATES, "2024-05-08", 5) is None and m.trade("Fed", "hawkish", "2024-05-08", 5, self.DATES, self.OPENS, 0, 0, 0, 0) is None

    def test_fed_hawkish_is_a_short_with_swap_and_costs_by_hand(self):
        t = m.trade("Fed", "hawkish", "2024-05-01", 1, self.DATES, self.OPENS, spread=0.0001, commission=0.00004, carry_pa=1.5, markup_pa=0.5)
        assert (t["direction"], t["entry"], t["exit"], t["days_held"]) == (-1, 1.0800, 1.0750, 2)
        assert t["gross"] == pytest.approx(0.0050)
        assert t["fin"] == pytest.approx((-1.5 - 0.5) / 100 * 2 / 365 * 1.0800)
        assert t["net"] == pytest.approx(0.0050 - 0.0001 - 0.00004 + t["fin"])
        assert t["net_bp"] == pytest.approx(1e4 * t["net"] / 1.0800) and t["net_bp"] == pytest.approx(43.904, abs=0.001) and t["correct"] is True

    def test_ecb_dovish_is_a_short_and_wrong_when_price_rises(self):
        t = m.trade("ECB", "dovish", "2024-05-03", 1, self.DATES, self.OPENS, 0, 0, 0, 0)       # entry Mon 1.0700, exit Tue 1.0720, short
        assert (t["direction"], t["gross"], t["days_held"], t["correct"]) == (-1, pytest.approx(-0.0020), 2, False)

    def test_boj_and_boc_flip(self):
        up = m.trade("BoJ", "hawkish", "2024-05-01", 5, self.DATES, self.OPENS, 0, 0, 0, 0)     # hawkish BoJ = short USDJPY; price 1.0800 -> 1.0790
        assert up["direction"] == -1 and up["gross"] == pytest.approx(0.0010) and up["days_held"] == 8 and up["correct"] is True
        boc = m.trade("BoC", "dovish", "2024-05-01", 1, self.DATES, self.OPENS, 0, 0, 0, 0)     # dovish BoC = long USDCAD; 1.0800 -> 1.0750
        assert boc["direction"] == 1 and boc["gross"] == pytest.approx(-0.0050) and boc["correct"] is False

    def test_zero_gross_is_excluded_from_accuracy(self):
        d, o = ["2024-05-01", "2024-05-02", "2024-05-03"], [1.0, 1.0, 1.0]
        assert m.trade("BoE", "hawkish", "2024-05-01", 1, d, o, 0, 0, 0, 0)["correct"] is None

    def test_swap_credit_when_carry_favours_the_position(self):
        t = m.trade("BoE", "hawkish", "2024-05-01", 1, self.DATES, self.OPENS, 0, 0, carry_pa=3.0, markup_pa=0.5)   # long, carry +3, markup 0.5 -> credit
        assert t["fin"] > 0 and t["fin"] == pytest.approx((3.0 - 0.5) / 100 * 2 / 365 * 1.0800)


class TestTextPipeline:
    import study35_text as T

    def test_masking_removes_names_and_dates_only(self):
        s = "At its meeting ending on 19 June 2024, the Monetary Policy Committee (MPC) of the Bank of England voted 7-2 to keep rates at 5.25% as inflation was 2.0% in May. The FOMC met on March 20, 2024."
        out = self.T.mask(s)
        for bad in ("Bank of England", "FOMC", "June", "2024", "Monetary Policy Committee", "March"):
            assert bad not in out
        assert "5.25%" in out and "inflation was 2.0%" in out and "voted 7-2" in out

    def test_masking_keeps_currency_country_and_economic_terms(self):
        out = self.T.mask("The euro depreciated against the US dollar while Japan's inflation eased.")
        assert out == "The euro depreciated against the US dollar while Japan's inflation eased."

    def test_prompt_is_binary_and_contains_both_statements(self):
        p = self.T.build_prompt("PREV TEXT", "CUR TEXT", ("hawkish", "dovish"))
        assert "hawkish or dovish" in p and "neutral" not in p.lower() and p.index("PREV TEXT") < p.index("CUR TEXT") and not p.startswith("<|begin_of_text|>")
        assert "neutral" in self.T.build_prompt("a", "b", ("hawkish", "neutral", "dovish"))

    def test_statement_truncated_to_the_frozen_length(self):
        p = self.T.build_prompt("x" * 20000, "y" * 20000, ("hawkish", "dovish"))
        assert p.count("x") == m.MAX_CHARS_PER_STATEMENT and p.count("y") >= m.MAX_CHARS_PER_STATEMENT and m.MAX_CHARS_PER_STATEMENT == self.T.MAX_CHARS
