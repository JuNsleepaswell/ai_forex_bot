"""Study 27 (Asian-range sweep at the London open, CRT on D1): freeze test, constants, trade mechanics on hand-built bars, null and gate logic, clock rules, validation on the real data."""
import datetime as dt
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study17_candlestick as s17  # noqa: E402
import study27_asian_sweep as s27  # noqa: E402

GATES_COMMIT = "369812d"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study27_asian_sweep.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study27_asian_sweep.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        block = new[new.index(KEY):new.rindex("# ====", 0, new.index(IMPL_MARK))]
        assert n(old[old.index(KEY):]) == n(block)

    def test_rule_constants(self):
        assert s27.GATES == ("G1", "G2", "G3", "G4", "G5") and s27.GATES_THAT_KILL == ("G1", "G4", "G5") and s27.TESTS == ("A", "B")
        assert s27.GATES_COUNTED_IN_TALLY == 10 and s27.NULL_DRAWS == 1000 and s27.NULL_SEED == 27 and s27.CLOCK_RULE == "always_eu"
        assert (s27.ASIAN_START_H, s27.ASIAN_END_H, s27.SWEEP_START_H, s27.SWEEP_END_H, s27.EXIT_H, s27.B_MAX_HOLD_BARS) == (0, 7, 7, 10, 16, 5)
        assert s27.COMMISSION_USD_PER_LOT_RT == 4.0 and s27.ECB_MIN_HIT == 0.95 and s27.ECB_SHIFT_MIN_GAP == 0.20

    def test_costs_are_the_study17_costs(self):
        assert s27.RT_COST_POINTS == s17.RT_COST_POINTS and s27.POINT_SIZE == s17.POINT_SIZE and s27.INSTRUMENTS == s17.INSTRUMENTS

    def test_registry_row(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 27')]
        assert len(r) == 1 and ",10," in r[0]


# ------------------------------------------------------------------ hand-built bars (winter 2022-01-10: server UTC+2, London = server - 2 h) ------------------------------------
def day_bars(over=None, drop=None, date="2022-01-10"):
    """24 flat hourly server bars for one winter day.  over: {server_hour: (O, H, L, C)}.  London 00:00 = server 02:00; 07:00 = 09:00; 08:00 = 10:00; 16:00 = 18:00."""
    idx = pd.date_range(date, periods=24, freq="h")
    df = pd.DataFrame({"Open": 1.1000, "High": 1.1005, "Low": 1.0995, "Close": 1.1000, "Volume": 100.0}, index=idx)
    for h, (o, hi, lo, c) in (over or {}).items():
        df.loc[idx[h], ["Open", "High", "Low", "Close"]] = [o, hi, lo, c]
    if drop is not None:
        df = df.drop(idx[drop])
    # a trailing bar the loader would normally drop is not needed here: build_a takes the frame as given
    return df


SWEEP_UP = {10: (1.1000, 1.1012, 1.0998, 1.1003), 11: (1.1003, 1.1004, 1.1002, 1.1003)}     # 08:00 London bar sweeps the 1.1005 high and closes back inside


class TestTestA:
    def test_fade_short_hits_target(self):
        h1 = day_bars({**SWEEP_UP, 13: (1.1003, 1.1004, 1.0990, 1.0992)})
        tr, sk = s27.build_a("EURUSD", h1)
        assert len(tr) == 1 and tr.direction[0] == -1 and tr.reason[0] == "target"
        rng = 0.0010
        assert tr.gross[0] == pytest.approx((1.1003 - 1.0995) / rng, abs=1e-6)
        cost = 6e-5 + 4.0 / 100_000
        assert tr.net[0] == pytest.approx(tr.gross[0] - cost / rng, abs=1e-6)

    def test_same_bar_stop_and_target_stop_first(self):
        h1 = day_bars({**SWEEP_UP, 11: (1.1003, 1.1020, 1.0990, 1.1000)})
        tr, _ = s27.build_a("EURUSD", h1)
        assert tr.reason[0] == "stop"
        stop = 1.1012 + 6e-5
        assert tr.gross[0] == pytest.approx(-(stop - 1.1003) / 0.0010, abs=1e-6)

    def test_time_exit_at_1600_london_open(self):
        quiet = {h: (1.1002, 1.1003, 1.1001, 1.1002) for h in range(12, 18)}
        h1 = day_bars({**SWEEP_UP, **quiet, 18: (1.1000, 1.1002, 1.0999, 1.1000)})
        tr, _ = s27.build_a("EURUSD", h1)
        assert tr.reason[0] == "time" and tr.gross[0] == pytest.approx(-(1.1000 - 1.1003) / 0.0010, abs=1e-6)

    def test_downside_sweep_goes_long(self):
        h1 = day_bars({10: (1.1000, 1.1002, 1.0988, 1.0997), 11: (1.0997, 1.0998, 1.0996, 1.0997), 13: (1.0997, 1.1010, 1.0996, 1.1008)})
        tr, _ = s27.build_a("EURUSD", h1)
        assert len(tr) == 1 and tr.direction[0] == 1 and tr.reason[0] == "target"

    def test_close_outside_range_is_a_breakout_not_a_sweep(self):
        h1 = day_bars({10: (1.1000, 1.1012, 1.0998, 1.1010)})
        tr, sk = s27.build_a("EURUSD", h1)
        assert tr.empty and sk["no_sweep"] == 1

    def test_one_trade_per_day_first_sweep(self):
        h1 = day_bars({**SWEEP_UP, 11: (1.1003, 1.1014, 1.1000, 1.1002)})     # a second sweep bar right after
        tr, _ = s27.build_a("EURUSD", h1)
        assert len(tr) == 1

    def test_bar_through_both_sides_is_not_a_sweep(self):
        h1 = day_bars({10: (1.1000, 1.1012, 1.0985, 1.1000)})
        tr, sk = s27.build_a("EURUSD", h1)
        assert tr.empty and sk["both_sides_bar"] == 1

    def test_entry_beyond_stop_is_skipped(self):
        h1 = day_bars({**SWEEP_UP, 11: (1.1020, 1.1021, 1.1019, 1.1020)})
        tr, sk = s27.build_a("EURUSD", h1)
        assert tr.empty and sk["bad_geometry"] == 1

    def test_missing_exit_bar_and_missing_asian_bar_skip_the_day(self):
        tr, sk = s27.build_a("EURUSD", day_bars(SWEEP_UP, drop=18))
        assert tr.empty and sk["exit_bar_missing"] == 1
        tr, sk = s27.build_a("EURUSD", day_bars(SWEEP_UP, drop=5))
        assert tr.empty and sk["asian_incomplete"] == 1

    def test_continuation_is_the_mirrored_trade(self):
        h1 = day_bars({**SWEEP_UP, 13: (1.1003, 1.1004, 1.0990, 1.0992)})
        tr, _ = s27.build_a("EURUSD", h1)
        sd, entry = abs(1.1003 - (1.1012 + 6e-5)), 1.1003
        assert tr.reason_m[0] == "stop"                          # a long from 1.1003 with the mirrored stop is hit by the 1.0990 low
        assert tr.gross_m[0] == pytest.approx(((entry - sd) - entry) / 0.0010, abs=1e-6)


class TestClockAndCosts:
    def test_gap_week_hour_differs_between_rules(self):
        idx = pd.DatetimeIndex(["2022-03-14 09:00"])                 # US summer time started 2022-03-13, EU on 2022-03-27
        assert to_hour(idx, "always_eu") == 7 and to_hour(idx, "study22") == 6 and to_hour(idx, "always_us") == 6
        idx = pd.DatetimeIndex(["2022-03-28 09:00", "2022-01-10 09:00"])    # both rules agree when EU and US are in the same season
        assert [to_hour(idx[[i]], "always_eu") for i in range(2)] == [7, 7]

    def test_eu_dst_boundaries(self):
        assert not s27.eu_dst(dt.date(2022, 3, 26)) and s27.eu_dst(dt.date(2022, 3, 27)) and s27.eu_dst(dt.date(2022, 10, 29)) and not s27.eu_dst(dt.date(2022, 10, 30))

    def test_twenty_five_hour_london_day_is_eight_asian_bars(self):
        d = pd.Timestamp("2022-10-30")
        assert (s27.london_instant(d, 7) - s27.london_instant(d, 0)) // s27.HOUR_NS == 8
        d = pd.Timestamp("2022-03-27")
        assert (s27.london_instant(d, 7) - s27.london_instant(d, 0)) // s27.HOUR_NS == 6

    def test_commission_units(self):
        assert s27.cost_price("EURUSD", 1.1)[2] == pytest.approx(4e-5)
        assert s27.cost_price("USDJPY", 150.0)[2] == pytest.approx(4 * 150.0 / 1e5)
        assert s27.cost_price("XAUUSD", 2000.0)[2] == pytest.approx(0.04)
        assert s27.cost_price("EURUSD", 1.1)[1] == pytest.approx(6e-5)


def to_hour(idx, rule):
    return int(s27.to_london(idx, rule)[0].hour)


# ------------------------------------------------------------------ Test B -------------------------------------------------------------------------
def d1_bars(rows, start="2022-01-03"):
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, index=idx, columns=["Open", "High", "Low", "Close"]).assign(Volume=1.0)


FLAT = (1.0950, 1.1000, 1.0900, 1.0950)


class TestTestB:
    def test_up_sweep_reversal_hits_target(self):
        rows = [FLAT, FLAT, (1.0990, 1.1020, 1.0950, 1.0990), (1.0980, 1.0985, 1.0940, 1.0950), (1.0950, 1.0960, 1.0930, 1.0940), (1.0940, 1.0945, 1.0890, 1.0895), FLAT, FLAT]
        tr, _ = s27.build_b("EURUSD", d1_bars(rows))
        assert len(tr) == 1 and tr.direction[0] == -1 and tr.reason[0] == "target"
        rng = 0.0100
        assert tr.gross[0] == pytest.approx(-(1.0900 - 1.0980) / rng, abs=1e-6)
        assert tr.hold_days[0] == 5                                # Thursday entry bar to Monday exit bar, inclusive

    def test_max_hold_five_bars_exits_at_the_close(self):
        quiet = (1.0980, 1.0985, 1.0975, 1.0978)
        rows = [FLAT, FLAT, (1.0990, 1.1020, 1.0950, 1.0990), quiet, quiet, quiet, quiet, (1.0980, 1.0985, 1.0975, 1.0977), FLAT]
        tr, _ = s27.build_b("EURUSD", d1_bars(rows))
        assert len(tr) == 1 and tr.reason[0] == "time"
        assert tr.gross[0] == pytest.approx(-(1.0977 - 1.0980) / 0.0100, abs=1e-6)

    def test_signal_while_in_position_is_ignored(self):
        quiet = (1.0980, 1.0985, 1.0975, 1.0978)
        rows = [FLAT, FLAT, (1.0990, 1.1020, 1.0950, 1.0990), (1.0985, 1.1010, 1.0970, 1.0990), (1.0990, 1.1015, 1.0975, 1.1000), quiet, quiet, quiet, FLAT, FLAT]
        tr, sk = s27.build_b("EURUSD", d1_bars(rows))
        assert len(tr) == 1 and sk["overlap_ignored"] >= 1

    def test_close_outside_yesterdays_range_is_no_signal(self):
        rows = [FLAT, FLAT, (1.0990, 1.1020, 1.0950, 1.1010), FLAT, FLAT, FLAT, FLAT, FLAT]
        tr, _ = s27.build_b("EURUSD", d1_bars(rows))
        assert tr.empty

    def test_financing_is_charged_per_calendar_day_held(self):
        quiet = (1.0980, 1.0985, 1.0975, 1.0978)
        rows = [FLAT, FLAT, (1.0990, 1.1020, 1.0950, 1.0990), quiet, quiet, quiet, quiet, quiet, FLAT]
        a, _ = s27.build_b("EURUSD", d1_bars(rows), None, 0.0)
        b, _ = s27.build_b("EURUSD", d1_bars(rows), None, 3.65)
        days = b.hold_days[0]
        assert days == 7                                         # Mon-Fri bars plus the weekend: entry date to exit date inclusive
        assert (b.net[0] - a.net[0]) == pytest.approx(-3.65 / 100 * days / 365 * 1.0980 / 0.0100, abs=1e-9)


# ------------------------------------------------------------------ gates, null, report ----------------------------------------------------------
def synth_trades(edge, n=1200, seed=1):
    idx = pd.bdate_range(s27.SAMPLE_START, s27.SAMPLE_END)
    rg = np.random.default_rng(seed)
    days = idx[np.sort(rg.integers(0, len(idx), n))]
    noise = rg.normal(0, 1.0, n)
    return pd.DataFrame({"ticker": rg.choice(list(s27.INSTRUMENTS), n), "day": days, "day_m": days, "net": edge + noise, "net_m": -edge - noise * 0 + rg.normal(0, 1.0, n),
                         "gross": edge + noise + 0.1, "gross_m": -edge + 0.1, "cost": 0.1, "fin": 0.0, "reason": "time"}), idx


class TestGates:
    def test_planted_edge_survives(self):
        tr, idx = synth_trades(0.5)
        r = s27.evaluate_test(tr, idx)
        assert r["verdict"] == "SURVIVES THIS SCREEN" and all(r["gates"][g]["pass"] for g in s27.GATES_THAT_KILL)

    def test_no_edge_is_killed(self):
        tr, idx = synth_trades(0.0, seed=3)
        r = s27.evaluate_test(tr, idx)
        assert r["verdict"] == "KILLED" and r["killed_by"]

    def test_few_trades_not_evaluable_all_gates_fail(self):
        tr, idx = synth_trades(0.5, n=50)
        r = s27.evaluate_test(tr, idx)
        assert not r["evaluable"] and not any(r["gates"][g]["pass"] for g in s27.GATES) and r["verdict"] == "KILLED"

    def test_null_is_deterministic_and_centred_without_edge(self):
        tr, idx = synth_trades(0.0, seed=5)
        tr["net_m"] = -tr["net"]                               # antisymmetric world: the null is symmetric around zero by construction
        a, b = s27.null_sharpes(tr, idx, 200), s27.null_sharpes(tr, idx, 200)
        assert np.array_equal(a, b) and abs(np.nanmedian(a)) < 0.4

    def test_sharpe_and_t(self):
        x = np.array([1.0, -1.0, 2.0, 0.0])
        assert s27.sharpe(x) == pytest.approx(x.mean() / x.std(ddof=1) * np.sqrt(252))
        assert s27.tstat(x) == pytest.approx(x.mean() / (x.std(ddof=1) / 2))

    def test_readme_status_before_run(self, tmp_path):
        assert "not yet run" in s27.readme_status(str(tmp_path))


# ------------------------------------------------------------------ real data -------------------------------------------------------------------------
def real_data():
    d = s27.data_dir()
    return d if os.path.exists(os.path.join(d, "EURUSD_H1.csv")) else None


@pytest.mark.skipif(real_data() is None, reason="data/study17_demo not available")
class TestRealData:
    def test_clock_validation_passes_and_study22_rule_fails_in_gap_weeks(self):
        h1s = {t: s27.load_bars(t, "H1") for t in s27.INSTRUMENTS}
        v = s27.validate_clock(h1s, s27.load_ecb())
        assert v["all_pass"], v
        eu, s22 = v["gap_days_pre_2022"]["always_eu"]["hit_highlow"], v["gap_days_pre_2022"]["study22"]["hit_highlow"]
        assert eu >= 0.95 and s22 < 0.80
