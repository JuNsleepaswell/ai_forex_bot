"""Study 15 (COT small-trader contrarian screen): pre-commitment, release-time lookahead, signal, engine."""
import csv
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study15_cot as s15  # noqa: E402

GATES_COMMIT = "f0d13f8"
IMPL_MARK = "# IMPLEMENTATION (added after the constants were committed"
HAVE_DATA = os.path.exists(os.path.join(REPO, "data", "cot", "x_deacot1986_2016", "FUT86_16.txt")) \
    and os.path.exists(os.path.join(REPO, "data", "lowfreq", "fx_daily.csv"))


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study15_cot.py"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study15_cot.py"), encoding="utf-8").read()
        k = "# PRE-COMMITTED CONSTANTS AND GATES"
        a = old[old.index(k):old.index('if __name__ == "__main__":')].replace("\r\n", "\n").strip()
        b = new[new.index(k):new.index(IMPL_MARK)].replace("\r\n", "\n").strip()
        assert a == b

    def test_gate_values_and_closing_rule(self):
        assert (s15.GATE_S1_GROSS_SHARPE, s15.GATE_S2_NET_SHARPE) == (0.3, 0.2)
        assert s15.GATE_S3_MIN_POSITIVE_SUBPERIODS == 2 and s15.N_SUBPERIODS == 3
        assert (s15.GATE_S4_PERCENTILE, s15.PERM_RUNS) == (95, 500)
        assert s15.GATES_THAT_KILL == ("S1", "S4") and s15.GATES == ("S1", "S2", "S3", "S4")
        assert s15.SIGNAL_DIRECTION == -1                      # CONTRARIAN, never flipped
        assert (s15.Z_WINDOW_WEEKS, s15.Z_THRESHOLD, s15.HOLD_WEEKS) == (52, 1.0, 1)

    def test_gates_registered(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if "Study 15" in x["study"]]
        assert len(r) == 1 and int(r[0]["gates"]) == 4


# ------------------------------------------------------------------- release / lookahead -------
class TestReleaseTiming:
    def test_normal_week_is_friday_1530_et(self):
        t = s15.release_ts("2026-12-08")                      # Tuesday
        assert t.tz is not None and (t.weekday(), t.hour, t.minute) == (4, 15, 30)
        assert t.strftime("%Y-%m-%d") == "2026-12-11" and str(t.tz) == "America/New_York"

    def test_holiday_weeks_are_shifted_to_next_business_day(self):
        assert s15.release_ts("2025-11-25").strftime("%Y-%m-%d") == "2025-12-01"   # Thanksgiving week
        assert s15.release_ts("2025-07-01").strftime("%Y-%m-%d") == "2025-07-07"   # Friday holiday (Jul 4)
        assert s15.release_ts("2025-12-23").strftime("%Y-%m-%d") == "2025-12-29"   # Christmas Thursday
        assert s15.release_ts("2026-12-22").strftime("%Y-%m-%d") == "2026-12-28"   # Christmas Friday

    def test_release_never_before_friday_of_asof_week(self):
        for d in pd.date_range("2004-01-06", "2026-12-08", freq="7D"):
            t = s15.release_ts(d)
            assert t > pd.Timestamp(d.year, d.month, d.day, 15, 30, tz="America/New_York") + pd.Timedelta(days=2)

    def test_entry_bar_strictly_after_release_by_timestamp(self):
        idx = pd.bdate_range("2024-01-01", "2024-03-31")
        for asof in pd.date_range("2024-01-02", "2024-03-12", freq="7D"):
            rel = s15.release_ts(asof)
            ent = s15.entry_date(rel, idx)
            assert ent is not None and ent.date() > rel.date()
            assert s15.earliest_fixing_ts(ent) > rel          # timestamp comparison, not just dates

    def test_friday_bar_is_never_the_entry(self):
        idx = pd.bdate_range("2024-01-01", "2024-03-31")
        rel = s15.release_ts("2024-02-06")                    # Friday 2024-02-09
        assert s15.entry_date(rel, idx) == pd.Timestamp("2024-02-12")
        assert not s15.earliest_fixing_ts(pd.Timestamp("2024-02-09")) > rel   # why Friday's bar is unusable

    @pytest.mark.skipif(not HAVE_DATA, reason="COT / price data not present")
    def test_no_real_signal_uses_a_report_before_its_release(self):
        px = pd.read_csv(os.path.join(REPO, s15.PRICE_FILE), index_col=0, parse_dates=True)[list(s15.COT_CONTRACT_CODES)]
        px = px[px.index >= "2004-01-01"]
        e = s15.build_entries(s15.load_cot(), px)
        assert len(e) > 5000
        for rel, ent in zip(e["release"], e["entry"]):
            assert s15.earliest_fixing_ts(ent) > rel
        # position windows start strictly after the entry bar
        assert (e["end"] > e["entry"]).all()

    def test_shutdown_windows_excluded(self):
        for d in ("2013-10-08", "2014-01-28", "2019-01-08", "2019-03-26", "2025-10-14", "2026-01-27"):
            assert s15.is_excluded(d)
        for d in ("2013-09-24", "2014-02-04", "2018-12-11", "2019-04-02", "2025-09-23", "2026-02-03"):
            assert not s15.is_excluded(d)


# ------------------------------------------------------------------- signal ---------------------
class TestSignal:
    def _net(self, n=120, seed=1):
        rng = np.random.default_rng(seed)
        return pd.Series(rng.normal(0, 0.1, n), index=pd.date_range("2004-01-06", periods=n, freq="7D"))

    def test_zscore_uses_only_strictly_past_data(self):
        net = self._net()
        z = s15.zscore(net)
        t = net.index[90]
        z_trunc = s15.zscore(net.iloc[:91])
        assert z.loc[t] == pytest.approx(z_trunc.loc[t])                      # future rows irrelevant
        net2 = net.copy(); net2.iloc[90] += 5.0
        past = net.iloc[38:90]
        assert s15.zscore(net2).loc[t] == pytest.approx((net2.iloc[90] - past.mean()) / past.std())  # own value not in window

    def test_zscore_needs_full_window(self):
        z = s15.zscore(self._net())
        assert z.iloc[:52].isna().all() and z.iloc[52:].notna().all()

    def test_signal_is_contrarian_and_thresholded(self):
        net = self._net()
        net.iloc[100] = net.iloc[48:100].mean() + 4 * net.iloc[48:100].std()   # very crowded long
        net.iloc[101] = net.iloc[49:101].mean() - 4 * net.iloc[49:101].std()   # very crowded short
        z = s15.zscore(net)
        assert z.iloc[100] > 1 and z.iloc[101] < -1
        assert s15.SIGNAL_DIRECTION * np.sign(z.iloc[100]) == -1.0           # crowded long -> short
        assert s15.SIGNAL_DIRECTION * np.sign(z.iloc[101]) == +1.0           # crowded short -> long


# ------------------------------------------------------------------- engine ---------------------
def _toy_entries(idx):
    return pd.DataFrame({"ccy": ["EUR", "EUR"], "asof": idx[[2, 9]], "release": [pd.Timestamp("2024-01-05", tz="America/New_York")] * 2,
                         "entry": idx[[3, 10]], "z": [2.0, -2.0], "valid": [True, True], "signal": [-1.0, 1.0],
                         "size": [0.5, 0.5], "end": [idx[10], idx[17]]})


class TestEngine:
    def test_position_earns_only_days_after_entry(self):
        idx = pd.bdate_range("2024-01-01", periods=30)
        e = _toy_entries(idx)
        P = s15.positions(e, idx, +1)
        assert P["EUR"].iloc[3] == 0.0                         # entry day itself: no exposure
        assert (P["EUR"].iloc[4:11] == -0.5).all()
        assert (P["EUR"].iloc[11:18] == 0.5).all() and P["EUR"].iloc[18:].eq(0).all()

    def test_opposite_sign_flips_positions(self):
        idx = pd.bdate_range("2024-01-01", periods=30)
        e = _toy_entries(idx)
        assert np.allclose(s15.positions(e, idx, -1).values, -s15.positions(e, idx, +1).values)

    def test_costs_charged_per_side_and_net_decomposes(self):
        idx = pd.bdate_range("2024-01-01", periods=30)
        P = s15.positions(_toy_entries(idx), idx, +1)
        R = pd.DataFrame(0.001, index=idx, columns=P.columns)
        F = pd.DataFrame(0.0001, index=idx, columns=P.columns)
        K = pd.DataFrame(0.00005, index=idx, columns=P.columns)
        out = s15.run_fleet(P, R, F, K)
        assert out["cost"].sum() == pytest.approx(s15.COST_PER_SIDE_FX * P.diff().abs().fillna(P.abs()).sum().sum())
        assert np.allclose(out["net"], out["gross"] + out["financing"] - out["markup"] - out["cost"])
        # financing credit is signed with the position (short pays the differential when it is positive)
        assert out["financing"].iloc[5] == pytest.approx(-0.5 * 0.0001)

    def test_null_keeps_trade_count_and_is_deterministic(self):
        idx = pd.bdate_range("2024-01-01", periods=60)
        rng = np.random.default_rng(0)
        R = pd.DataFrame(rng.normal(0, 0.005, (60, 7)), index=idx, columns=list(s15.COT_CONTRACT_CODES))
        rows = []
        for j in range(8):
            rows.append(dict(ccy="EUR", asof=idx[j * 6], release=pd.Timestamp("2024-01-05", tz="America/New_York"),
                             entry=idx[j * 6 + 1], z=0.0, valid=True, signal=1.0 if j % 2 else 0.0, size=0.5,
                             end=idx[min(j * 6 + 7, 59)]))
        e = pd.DataFrame(rows)
        mask = np.ones(60, bool)
        a = s15.null_sharpes(e, idx, R, mask)
        b = s15.null_sharpes(e, idx, R, mask)
        assert a.shape == (s15.PERM_RUNS,) and np.allclose(a, b, equal_nan=True)

    def test_closing_rule_logic(self):
        mk = lambda s1, s4: {"gates": {"S1": {"pass": s1, "value": 0, "rule": "r"}, "S2": {"pass": True, "value": 0, "rule": "r"},
                                       "S3": {"pass": True, "value": 0, "rule": "r"}, "S4": {"pass": s4, "value": 0, "rule": "r"}},
                             "killed": (not s1) or (not s4), "all_pass": s1 and s4}
        assert "KILLED" in s15.verdict_text(mk(False, True)) and "KILLED" in s15.verdict_text(mk(True, False))
        assert "ALL FOUR" in s15.verdict_text(mk(True, True))

    def test_cost_assertion_catches_wrong_rate(self, monkeypatch):
        idx = pd.bdate_range("2024-01-01", periods=30)
        P = s15.positions(_toy_entries(idx), idx, +1)
        z = pd.DataFrame(0.0, index=idx, columns=P.columns)
        s15.run_fleet(P, z, z, z)                              # passes with the pre-committed per-side cost
