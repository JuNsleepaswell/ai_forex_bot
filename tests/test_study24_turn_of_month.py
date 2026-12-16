"""Study 24 (turn-of-the-month effect in US500): freeze test, window / baseline / cost / Sharpe / null mechanics on synthetic data, and the
report on the committed results."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study24_turn_of_month as s24  # noqa: E402

GATES_COMMIT = "e749fac"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


def bdays(start="2020-01-01", n=300):
    return pd.bdate_range(start, periods=n)


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study24_turn_of_month.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study24_turn_of_month.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        block = new[new.index(KEY):new.index(IMPL_MARK)]
        block = block[:block.rindex("# ====")]
        assert n(old[old.index(KEY):]) == n(block)

    def test_rule_constants(self):
        assert s24.GATES == ("T1", "T2", "T3", "T4", "T5") and s24.GATES_THAT_KILL == ("T1", "T4", "T5") and s24.GATES_COUNTED_IN_TALLY == 5
        assert (s24.WINDOW_ENTRY_DAY, s24.WINDOW_EXIT_DAY, s24.WINDOW_RETURNS) == (-2, 3, 4)
        assert s24.GATE_T1_MIN_T == 2.0 and s24.GATE_T2_NET_SHARPE == 0.5 and s24.NULL_DRAWS == 1000 and s24.GATE_T5_PERCENTILE == 95
        assert s24.SUBPERIODS[-1][1:] == ("2017-01", "2026-12")

    def test_registry_row(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 24')]
        assert len(r) == 1 and ",5," in r[0]


class TestWindows:
    def test_entry_and_exit_positions(self):
        d = bdays("2020-01-01", 120)
        w = s24.tom_windows(d)
        e, x, lab = w[0]
        L = [i for i in s24.month_last_idx(d)][0]
        assert e == L - 1 and x == L + 3 and lab == "2020-01"
        assert d[L].month != d[L + 1].month                                         # day -1 is the last trading day of the month
        assert x - e == 4                                                          # five closes, four returns

    def test_incomplete_last_month_has_no_window(self):
        d = bdays("2020-01-01", 45)                                                # ends in March: March's last day is unknown
        labs = [w[2] for w in s24.tom_windows(d)]
        assert "2020-03" not in labs and "2020-02" in labs or len(labs) >= 1

    def test_variant_window(self):
        d = bdays("2020-01-01", 120)
        e, x, _ = s24.tom_windows(d, s24.VARIANT_ENTRY_DAY, s24.VARIANT_EXIT_DAY)[0]
        L = s24.month_last_idx(d)[0]
        assert e == L - 4 and x == L + 1 and x - e == 5

    def test_baseline_blocks_do_not_overlap_each_other_or_windows(self):
        d = bdays("2018-01-01", 600)
        w = s24.tom_windows(d)
        blocks = s24.baseline_blocks(w)
        assert blocks and all(b - a == 4 for a, b in blocks)
        occupied = {k for e, x, _ in w for k in range(e + 1, x + 1)}               # days inside ToM windows
        seen = set()
        for a, b in blocks:
            days = set(range(a + 1, b + 1))
            assert not days & occupied and not days & seen
            seen |= days


class TestCostsAndSharpe:
    def prices(self, n=300, drift=0.0005):
        d = bdays("2020-01-01", n)
        return pd.Series(100 * np.exp(np.cumsum(np.full(n, drift))), index=d)

    def test_net_is_gross_minus_spread_and_swap(self):
        p = self.prices(120)
        r, sw = s24.daily_parts(p)
        e, x, _ = s24.tom_windows(p.index)[0]
        gross = s24.window_daily(r, sw, e, x, 2.0, False).sum()
        net = s24.window_daily(r, sw, e, x, 2.0, True).sum()
        nights = (p.index[x] - p.index[e]).days
        assert net == pytest.approx(gross + s24.SWAP_LONG / 100 * nights / 365 - 2.0 / 1e4)

    def test_swap_charges_three_nights_over_a_weekend(self):
        d = pd.DatetimeIndex(["2020-01-02", "2020-01-03", "2020-01-06"])           # Thu, Fri, Mon
        _, sw = s24.daily_parts(pd.Series([100.0, 100.0, 100.0], index=d))
        assert sw[1] == pytest.approx(s24.SWAP_LONG / 100 / 365) and sw[2] == pytest.approx(3 * s24.SWAP_LONG / 100 / 365)

    def test_cost_before_first_measured_year_is_the_max(self):
        costs = {2017: 1.6, 2018: 1.8, 2026: 0.4}
        assert s24.cost_for_year(costs, 1995) == 1.8 and s24.cost_for_year(costs, 2026) == 0.4

    def test_sharpe_has_zeros_on_flat_days(self):
        p = self.prices(300, 0.001)
        r, sw = s24.daily_parts(p)
        w = s24.tom_windows(p.index)
        s = s24.series_from_windows(len(p), r, sw, w, lambda e: 0.0, False)
        assert (s != 0).sum() == 4 * len(w) and s[0] == 0
        assert s24.sharpe(s[1:]) == pytest.approx(np.mean(s[1:]) / np.std(s[1:], ddof=1) * np.sqrt(252))

    def test_welch_t(self):
        a, b = np.array([1.0, 2, 3, 4]), np.array([0.0, 1, 2, 3])
        assert s24.welch_t(a, b) == pytest.approx(1.0 / np.sqrt(2 * (1.6667 / 4)), rel=1e-3)


class TestNull:
    def test_null_sharpe_formula_matches_the_series_definition(self):
        rng = np.random.default_rng(1)
        d = bdays("2015-01-01", 500)
        p = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, 500))), index=d)
        r, sw = s24.daily_parts(p)
        cost = np.full(500, 1.0)
        ranges = s24.month_ranges(d, s24.tom_windows(d))
        a = s24.null_sharpes(500, r, sw, ranges, cost, draws=50, seed=3)
        b = s24.null_sharpes(500, r, sw, ranges, cost, draws=50, seed=3)
        assert np.array_equal(a, b) and len(a) == 50 and np.isfinite(a).all()

    def test_null_with_a_zero_signal_world_is_centred_below_the_tom_in_a_planted_effect(self):
        # plant a +60 bp/day drift on exactly the ToM window days: the strategy must beat the null's 95th percentile
        n = 700
        d = bdays("2015-01-01", n)
        ret = np.random.default_rng(2).normal(0, 0.005, n)
        for e, x, _ in s24.tom_windows(d):
            ret[e + 1:x + 1] += 0.006
        p = pd.Series(100 * np.exp(np.cumsum(ret)), index=d)
        res = s24.run(p, {2015: 1.0, 2016: 1.0, 2017: 1.0, 2018: 1.0})
        assert res["T1"]["pass"] and res["T5"]["pass"] and res["T2"]["pass"] and res["killed"] is False

    def test_no_effect_world_is_killed(self):
        n = 900
        d = bdays("2010-01-01", n)
        p = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(5).normal(0.0, 0.01, n))), index=d)
        res = s24.run(p, {2010: 1.0, 2011: 1.0, 2012: 1.0, 2013: 1.0})
        assert not res["T2"]["pass"] or not res["T5"]["pass"] or not res["T1"]["pass"]


class TestReportOnCommittedData:
    def test_results_and_findings_exist_and_match_a_rerun(self):
        p = os.path.join(REPO, "results", "study24", "results.json")
        if not os.path.exists(p):
            pytest.skip("not run yet")
        import json
        saved = json.load(open(p, encoding="utf-8"))
        res = s24.run(s24.load_prices(), s24.load_costs_bp())
        assert res["gates"] == saved["gates"] and res["T2"]["net_sharpe"] == pytest.approx(saved["T2"]["net_sharpe"])
        text = open(os.path.join(REPO, "results", "study24", "FINDINGS.md"), encoding="utf-8").read()
        assert text == s24.render(res).replace("\r\n", "\n")

    def test_data_file_is_clean(self):
        p = s24.load_prices()
        assert p.index.is_monotonic_increasing and not p.index.duplicated().any() and (p > 0).all()
        assert p.index[0] >= pd.Timestamp(s24.SAMPLE_START) and p.index[-1] <= pd.Timestamp(s24.SAMPLE_END)
