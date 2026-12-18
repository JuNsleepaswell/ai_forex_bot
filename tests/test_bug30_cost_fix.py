"""Bug #30 tests: contract-size commission conversion, the corrected 13a table, the FX double-count removal, and reproduction of the published originals."""
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import bug30_cost_fix as b  # noqa: E402

DATA = os.environ.get("AI_FOREX_DATA_DIR", os.path.join(os.path.dirname(REPO), "ai_forex_bot", "data", "study17_demo"))
needs_data = pytest.mark.skipif(not os.path.exists(os.path.join(DATA, "USDJPY_D1.csv")), reason="D1 data not available")
FX6 = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD")


class TestConversion:
    def test_by_hand(self):
        assert b.commission_points(5.0, 100_000, 1e-5) == pytest.approx(5.0)          # EURUSD: $5 / (100k x 1e-5 = $1 per point)
        assert b.commission_points(5.0, 100, 0.01) == pytest.approx(5.0)              # gold, 100 oz, 0.01 point: $1 per point
        assert b.commission_points(5.0, 10, 0.01) == pytest.approx(50.0)              # gold micro, 10 oz
        assert b.commission_points(5.0, 5000, 0.001) == pytest.approx(1.0)            # silver, 5000 oz, 0.001 point: $5 per point
        assert b.commission_points(5.0, 100_000, 0.001, 1 / 159.35) == pytest.approx(7.9675, abs=1e-3)   # USDJPY at 159.35
        # the 13a (wrong for gold) tick-value route reproduces the published 500
        assert 5.0 * 0.01 / (0.01 * 0.01) == pytest.approx(500.0)


class TestTable:
    @needs_data
    def test_only_metals_change(self):
        tb = b.corrected_table(DATA)
        chg = sorted(tb.index[tb.rt_old != tb.rt_new])
        assert chg == ["XAGUSD", "XAUUSD", "XAUUSDmicro"]
        assert tb.loc["XAUUSD", "spread_med_pts"] == pytest.approx(19.28) and tb.loc["XAUUSD", "comm_pts_old"] == pytest.approx(500.0)
        assert tb.loc["XAUUSD", "comm_pts_new"] == pytest.approx(5.0) and tb.loc["XAUUSD", "rt_new"] == pytest.approx(24.28) and tb.loc["XAUUSD", "rt_old"] == pytest.approx(519.28)
        assert tb.loc["XAUUSDmicro", "rt_new"] == pytest.approx(13.96 + 50.0) and tb.loc["XAGUSD", "rt_new"] == pytest.approx(101.0)
        assert tb.loc["XAUUSD", "ratio_active_new"] < 0.10 < tb.loc["XAUUSD", "ratio_active_old"]

    @needs_data
    def test_fx_round_trip_is_spread_plus_commission_and_unchanged(self):
        tb = b.corrected_table(DATA)
        for s in FX6:
            assert tb.loc[s, "rt_new"] == tb.loc[s, "rt_old"]
            assert tb.loc[s, "spread_med_pts"] + tb.loc[s, "comm_pts_new"] == pytest.approx(tb.loc[s, "rt_old"], abs=0.011)
        assert tb.loc["EURUSD", "spread_med_pts"] == pytest.approx(1.0) and tb.loc["EURUSD", "comm_pts_new"] == pytest.approx(5.0)

    @needs_data
    def test_study_dicts(self):
        d = b.study_cost_dicts(DATA)
        assert d["rt_incl_commission_old"]["XAUUSD"] == 519.28 and d["rt_incl_commission"]["XAUUSD"] == pytest.approx(24.28)
        assert all(d["rt_incl_commission"][s] == d["rt_incl_commission_old"][s] for s in FX6)
        assert d["spread_only"]["EURUSD"] == 1.0 and d["spread_only"]["USDCAD"] == pytest.approx(3.72)


class TestPatchedStudies:
    @needs_data
    def test_cost_price_double_count_removed_and_gold_fixed(self):
        os.environ["AI_FOREX_DATA_DIR"] = DATA
        import bug30_recompute as r
        import study27_asian_sweep as s27
        try:
            r.apply("orig")
            assert s27.cost_price("EURUSD", 1.1)[0] == pytest.approx(6e-5 + 4e-5)       # 13a RT (already incl. $5) + $4 on top: double count
            assert s27.cost_price("XAUUSD", 3000.0)[0] == pytest.approx(5.1928 + 0.04)
            r.apply("fixed")
            assert s27.cost_price("EURUSD", 1.1)[0] == pytest.approx(1e-5 + 4e-5)       # spread 1.00 pt + $4/lot
            assert s27.cost_price("USDJPY", 150.0)[0] == pytest.approx(1.33 * 1e-3 + 4 / 100_000 * 150.0)
            assert s27.cost_price("XAUUSD", 3000.0)[0] == pytest.approx(19.28 * 0.01 + 4 / 100)
            assert s27.RT_COST_POINTS["XAUUSD"] == pytest.approx(24.28) and s27.RT_COST_POINTS["EURUSD"] == 6.00   # the stop-buffer rule input: gold fixed, FX as 13a
        finally:
            r.apply("orig")
        assert s27.cost_price("EURUSD", 1.1)[0] == pytest.approx(1e-4) and s27.RT_COST_POINTS["XAUUSD"] == 519.28

    @needs_data
    def test_study_cost_dicts_patched_in_place(self):
        os.environ["AI_FOREX_DATA_DIR"] = DATA
        import bug30_recompute as r
        import study17_candlestick as s17
        import study18_cnn_raw as s18
        try:
            r.apply("fixed")
            assert s17.RT_COST_POINTS["XAUUSD"] == pytest.approx(24.28) and s18.COST_PIPS["XAUUSD"] == pytest.approx(2.428) and s18.COST_PIPS["EURUSD"] == pytest.approx(0.6)
        finally:
            r.apply("orig")
        assert s18.COST_PIPS["XAUUSD"] == pytest.approx(51.928)


class TestReproduction:
    def test_original_runs_reproduce_saved_results(self):
        p = os.path.join(REPO, "results", "bug30", "raw_s17.json")
        if not os.path.exists(p):
            pytest.skip("raw results not present")
        d = json.load(open(p))
        assert all(abs(d["saved"][k]["value"] - d["orig"]["gates"][k]["value"]) < 1e-9 for k in d["saved"])
        s27 = json.load(open(os.path.join(REPO, "results", "bug30", "raw_s27.json")))
        assert s27["orig"]["A"]["n"] == 8770 and s27["orig"]["B"]["n"] == 4067 and s27["fixed"]["A"]["verdict"] == "KILLED" and s27["fixed"]["B"]["verdict"] == "KILLED"
        s33 = json.load(open(os.path.join(REPO, "results", "bug30", "raw_s33.json")))
        assert set(s33["fixed"]["HOLDOUT"]["verdict"].values()) == {"KILLED"} and not any(g["pass"] for c in s33["fixed"]["HOLDOUT"]["gates"].values() for g in c.values())
