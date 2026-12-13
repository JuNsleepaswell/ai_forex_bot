"""Tests for the post-hoc DJI30 robustness study (src/dji30_robustness.py)."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import dji30_robustness as dr  # noqa: E402
import execution_study as es  # noqa: E402

GATES_COMMIT = "257214d"
MARK = "# IMPLEMENTATION (added after the constants were committed"


def _fake_ood(n=900, seed=0, n_seeds=5):
    rng = np.random.default_rng(seed)
    closes = 30000 * np.exp(np.cumsum(rng.normal(0, 3e-4, n + 50)))
    ts = pd.date_range("2022-01-03 01:00", periods=n, freq="h")
    return {"ticker": "DJI30", "probas": rng.uniform(0.3, 0.7, (n, n_seeds)),
            "closes_full": closes, "oos_df_pos": np.arange(n) + 10, "timestamps": ts,
            "avg_close": float(closes.mean()), "pip_size": 0.01}


class TestPreCommitIntegrity:
    def test_constants_block_unchanged_since_gate_commit(self):
        """The gates were committed before any result; the constants must still match that commit."""
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/dji30_robustness.py"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "dji30_robustness.py"), encoding="utf-8").read()
        k = "# PRE-COMMITTED CONSTANTS AND GATES"
        end = 'if __name__ == "__main__":'
        a = old[old.index(k):old.index(end)].replace("\r\n", "\n").strip()
        b = new[new.index(k):new.index(MARK)].replace("\r\n", "\n")
        b = b[:b.rindex("# ====")].strip()          # drop the banner that opens the implementation
        assert a == b

    def test_gate_values(self):
        assert dr.G2_MIN_POSITIVE_SUBPERIODS == 2 and dr.N_SUBPERIODS == 3
        assert dr.G3_SHARPE_MIN_P50 == 0.4 and dr.G3_SHARPE_MIN_P90 == 0.0
        assert dr.G4_SHARPE_MIN == 0.4 and dr.G5_N_PERM == 500 and dr.G5_PERCENTILE == 95
        assert dr.DSR_N_TRIALS == 17 and dr.GATES_THAT_CLOSE_H1 == ("G2", "G3", "G5")


class TestSeries:
    def test_net_equals_exp2b_sharpe_matrix(self):
        o = _fake_ood()
        S = dr.Series(o)
        for c in (0.0, 50.0, 100.0):
            mine = dr.sharpes(S.net(c))
            ref = es._sharpe_matrix(o, 1, [c])[0]
            assert np.allclose(mine, ref)

    def test_median_over_seeds_not_ensemble(self):
        o = _fake_ood()
        S = dr.Series(o)
        assert dr.med_sharpe(S.net(100.0)) == pytest.approx(float(np.median(es._sharpe_matrix(o, 1, [100.0])[0])))


class TestRollover:
    def _w(self, a, b, triple=None):
        ts = pd.DatetimeIndex([pd.Timestamp(a)])
        nx = pd.DatetimeIndex([pd.Timestamp(b)])
        return dr.rollover_weights(ts, nx, triple)[0]

    def test_interval_ending_at_midnight_is_charged(self):
        # bar 22:00 Tue: close 23:00 -> close of the 23:00 bar = Wed 00:00 = the rollover instant
        assert self._w("2024-01-02 22:00", "2024-01-02 23:00") == 1.0

    def test_interval_starting_at_midnight_is_not_charged(self):
        # bar 23:00: entered at 00:00 (market closed, executes after rollover) -> not charged
        assert self._w("2024-01-02 23:00", "2024-01-03 01:00") == 0.0

    def test_intraday_does_not_cross(self):
        assert self._w("2024-01-02 10:00", "2024-01-02 11:00") == 0.0

    def test_triple_day_weight(self):
        # Wednesday (weekday 2): the rollover ending Wednesday is charged x3
        assert self._w("2024-01-03 22:00", "2024-01-03 23:00", triple=2) == 3.0
        assert self._w("2024-01-03 22:00", "2024-01-03 23:00", triple=4) == 1.0

    def test_weekend_gap_interval_charges_nothing_extra(self):
        # Fri 22:00 bar ends at the Fri/Sat rollover (charged, triple on Friday);
        # the Fri 23:00 -> Mon 01:00 interval spans only Sat/Sun/Mon midnights = no charge
        assert self._w("2024-01-05 22:00", "2024-01-05 23:00", triple=4) == 3.0
        assert self._w("2024-01-05 23:00", "2024-01-08 01:00", triple=4) == 0.0
        # Sunday midnight (day ending Sat) never charges even if the interval ends after it
        assert self._w("2024-01-06 12:00", "2024-01-07 05:00") == 0.0

    def test_missing_next_bar_is_zero(self):
        ts = pd.DatetimeIndex(["2024-01-02 23:00"])
        nx = pd.DatetimeIndex([pd.NaT])
        assert dr.rollover_weights(ts, nx, None)[0] == 0.0


class TestSwapCheck:
    def test_swap_reduces_sharpe_and_counts_trades(self):
        o = _fake_ood(n=1500)
        S = dr.Series(o)
        swap = {"swap_long": -7.38, "swap_short": -0.80, "swap_mode": 5, "swap_rollover3days": 4, "source": "test"}
        r = dr.check4(S, swap)
        assert r["sharpe_after"] <= r["sharpe_before"] + 1e-12
        assert r["median_trades_crossing_rollover"] <= r["median_trades"]

    def test_positive_swap_is_a_credit(self):
        o = _fake_ood(n=1500)
        S = dr.Series(o)
        pos = {"swap_long": 7.0, "swap_short": 7.0, "swap_mode": 5, "swap_rollover3days": 4, "source": "t"}
        r = dr.check4(S, pos)
        assert r["sharpe_after"] >= r["sharpe_before"] - 1e-12

    def test_unexpected_swap_mode_refused(self):
        S = dr.Series(_fake_ood(n=300))
        with pytest.raises(AssertionError):
            dr.check4(S, {"swap_long": -1, "swap_short": -1, "swap_mode": 1, "swap_rollover3days": 4, "source": "t"})

    def test_trade_runs(self):
        assert dr.trade_runs(np.array([0, 1, 1, 0, -1, -1, 1])) == [(1, 3), (4, 6), (6, 7)]


class TestSignalTimeCost:
    def test_weighted_quantile(self):
        v = np.array([1.0, 2.0, 3.0, 4.0])
        assert dr.weighted_quantile(v, np.ones(4), 50) == 2.0
        assert dr.weighted_quantile(v, np.array([0, 0, 0, 1.0]), 50) == 4.0

    def test_mixture_uses_signal_hours_and_drops_hours_without_ticks(self):
        rows = []
        for d in range(5):
            for sec in (1, 2, 3):
                rows.append((pd.Timestamp(f"2026-08-1{d} 10:00:0{sec}"), 100.0, 101.0))   # 100 pips
                rows.append((pd.Timestamp(f"2026-08-1{d} 15:00:0{sec}"), 100.0, 105.0))   # 500 pips
        t = pd.DataFrame(rows, columns=["time_utc", "bid", "ask"])
        t["spread_pips"] = (t.ask - t.bid) / 0.01
        # 90% of signals at 10h, 5% at 15h, 5% at hour 0 (no ticks)
        hours = np.array([10] * 90 + [15] * 5 + [0] * 5)
        r = dr.signal_time_cost(t, hours)
        assert r["p50"] == 100.0 and r["p90"] == 100.0
        assert r["share_signals_at_hours_without_ticks"] == pytest.approx(0.05)
        hours2 = np.array([10] * 50 + [15] * 50)
        r2 = dr.signal_time_cost(t, hours2)
        assert r2["p90"] == 500.0


class TestPermutationAndDsr:
    def test_random_signal_is_not_flagged_as_skill(self):
        S = dr.Series(_fake_ood(n=3000, seed=3, n_seeds=4))
        r = dr.check5(S)
        assert r["n_perm"] == 500 and r["null_min"] <= r["null_median"] <= r["null_max"]
        assert r["passed"] == (r["observed"] > r["null_p95"])

    def test_dsr_decreases_with_more_trials_and_is_probability(self):
        trials = np.linspace(-0.5, 1.0, 17)
        a = dr.dsr(1.0, trials, 30000, 0.0, 3.0, 2)
        b = dr.dsr(1.0, trials, 30000, 0.0, 3.0, 17)
        assert 0.0 <= b["dsr"] <= a["dsr"] <= 1.0
        assert b["sr0_period"] > a["sr0_period"]

    def test_dsr_high_sharpe_near_one(self):
        r = dr.dsr(3.0, np.linspace(-0.2, 0.3, 17), 40000, 0.0, 3.0, 17)
        assert r["dsr"] > 0.99


class TestVerdictAndStatus:
    def _r(self, g2, g3, g4, g5):
        return {"check2": {"passed": g2}, "check3": {"passed": g3}, "check4": {"passed": g4}, "check5": {"passed": g5}}

    def test_closing_rule(self):
        assert dr.verdict(self._r(True, True, True, True))["overall_pass"]
        for bad in range(3):
            args = [True, True, True, True]
            args[[0, 1, 3][bad]] = False
            v = dr.verdict(self._r(*args))
            assert v["h1_closed_on_all_instruments"] and not v["overall_pass"]

    def test_g4_failure_fails_the_study_and_closes_h1_by_amendment(self):
        v = dr.verdict(self._r(True, True, False, True))
        assert v["study_failed"] and v["failed_gates"] == ["G4"]
        assert v["closing_failures"] == []            # pre-committed closing rule untouched
        assert v["h1_closed_on_all_instruments"]      # amendment 2026-12-14: overall FAIL closes H1
        assert dr.GATES_THAT_CLOSE_H1 == ("G2", "G3", "G5")

    def test_read_swap_never_touches_mt5_when_reread_disabled(self, monkeypatch):
        assert dr.SWAP_REREAD_FROM_MT5 is False
        monkeypatch.setitem(sys.modules, "MetaTrader5", None)     # any import would raise
        sw = dr.read_swap()
        assert sw["swap_long"] == -7.38 and "deliberately not performed" in sw["source"]

    def test_status_line_generated_from_csv(self, tmp_path):
        d = tmp_path / "results" / "execution_study"
        d.mkdir(parents=True)
        pd.DataFrame([{"ticker": "DJI30", "be_sharpe_hi": 134.4, "measured_rt_pips": 100.0}]).to_csv(
            d / "exp2b_pair_breakeven.csv", index=False)
        s = dr.dji30_status(str(tmp_path))
        assert "134.4" in s and "clears" in s and "not yet run" in s
        import json
        (tmp_path / "results" / "dji30_robustness").mkdir()
        import json
        res = {"verdict": {"gates": {"G2": True, "G3": True, "G4": False, "G5": True}, "overall_pass": False,
                           "study_failed": True, "failed_gates": ["G4"], "h1_closed_on_all_instruments": True},
               "check2": {"n_positive": 2, "sub": [{"net_sharpe": 0.7}, {"net_sharpe": 1.0}, {"net_sharpe": -0.4}]},
               "check3": {"sharpe_p50": 0.5, "sharpe_p90": 0.2},
               "check4": {"sharpe_after": 0.297, "triple_day_assumed": True,
                          "swap": {"swap_long": -7.38, "swap_short": -0.8, "swap_mode": 5, "source": "x; MT5 unavailable"}},
               "check5": {"observed": 0.478, "null_p95": 0.45, "always_long_sharpe": 0.746},
               "check6": {"dsr": 0.001, "n_trials": 17},
               "check1": {"rows": [{"ticker": "US500", "window": "full OOS", "net_sharpe": -2.2},
                                   {"ticker": "NDX100", "window": "full OOS", "net_sharpe": -0.01}]}}
        json.dump(res, open(tmp_path / "results" / "dji30_robustness" / "results.json", "w"))
        s2 = dr.dji30_status(str(tmp_path))
        assert "FAILS (G4: Sharpe 0.297 after financing vs 0.4 gate)" in s2
        assert "always-long Sharpe 0.746 > strategy 0.478" in s2 and "deflated Sharpe ratio 0.001 over 17 trials" in s2
        assert "sibling indices fail" in s2 and "sub-period 3 Sharpe -0.400 (negative)" in s2
        assert "recorded fallback" in s2 and "deliberately NOT done" in s2
        h = dr.h1_verdict(str(tmp_path))
        assert "CLOSED on all instruments" in h and "DJI30" in h

    def test_render_smoke(self):
        S = dr.Series(_fake_ood(n=2500, seed=2, n_seeds=3))
        swap = {"swap_long": -7.38, "swap_short": -0.8, "swap_mode": 5, "swap_rollover3days": None, "source": "t"}
        series = {"DJI30": S, "US500": S, "NDX100": S}
        t = pd.DataFrame({"time_utc": pd.to_datetime(["2026-08-12 10:00:01", "2026-08-12 10:00:02"]),
                          "bid": [1.0, 1.0], "ask": [2.0, 2.0]})
        t["spread_pips"] = 100.0
        r = {"check1": dr.check1(series), "check2": dr.check2(S), "check3": dr.check3(S, t),
             "check4": dr.check4(S, swap), "check5": dr.check5(S),
             "trials": [{"ticker": f"T{i}", "cost_pips": 0.6, "net_sharpe": 0.1 * i} for i in range(17)]}
        r["check6"] = dr.check6(S, r["trials"])
        r["check7"] = dr.check7(S)
        r["sharpe_at_measured"] = 0.0
        r["verdict"] = dr.verdict(r)
        md = dr.render(r)
        assert "POST-HOC" in md and "Deflated Sharpe ratio" in md and "## 7. Session gaps" in md
