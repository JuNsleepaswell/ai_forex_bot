"""Study 21 (engine cross-check): freeze test, EA/Python constant parity, comparator and mismatch classes on synthetic logs.
The Strategy Tester itself is not run here; these tests check that the comparison would detect each kind of disagreement."""
import csv
import os
import re
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study17_candlestick as s17  # noqa: E402
import study21_engine_xcheck as s21  # noqa: E402

GATES_COMMIT = "958310c"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"
MQ5 = open(os.path.join(REPO, "mql5", "Study21_Candles.mq5"), encoding="utf-8").read()


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study21_engine_xcheck.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study21_engine_xcheck.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        assert n(old[old.index(KEY):]) == n(new[new.index(KEY):new.index(IMPL_MARK)])

    def test_gate_values_and_registry(self):
        assert s21.GATES == ("X1", "X2", "X3") and (s21.GATE_X1_MAX_COUNT_REL_DIFF, s21.GATE_X2_MIN_MATCH_SHARE, s21.GATE_X3_MAX_MEDIAN_PIPS_DIFF) == (0.02, 0.95, 0.10)
        assert s21.INSTRUMENTS == ("EURUSD", "USDJPY") and s21.TESTER_MODEL == 4
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if "Study 21" in x["study"]]
        assert len(r) == 1 and int(r[0]["gates"]) == s21.GATES_COUNTED_IN_TALLY == 3


class TestEAMatchesStudy17Constants:
    """The .mq5 inputs must equal Study 17's constants (the port changes no rule)."""
    def _inp(self, name):
        return re.search(rf"input\s+\w+\s+{name}\s*=\s*([^;]+);", MQ5).group(1).strip()

    def test_inputs_equal_study17(self):
        assert int(self._inp("InpHoldBars")) == s17.HOLD_BARS
        assert int(self._inp("InpSmaPeriod")) == s17.D1_SMA_PERIOD
        assert int(self._inp("InpPipPoints")) == s17.PIP_POINTS == s21.PIP_POINTS
        assert float(self._inp("InpPinWickFrac")) == s17.PIN_WICK_FRAC
        assert int(self._inp("InpMagic")) == s21.EA_MAGIC
        assert int(re.search(r"#define BAR_SEC (\d+)", MQ5).group(1)) == s17.BAR_SECONDS

    def test_ea_csv_header_matches_the_declared_columns(self):
        hdr = re.search(r'FileWrite\(g_file, ("symbol".*?)\);', MQ5, re.S).group(1)
        assert re.findall(r'"(\w+)"', hdr) == s21.EA_COLUMNS

    def test_ea_has_exactly_the_three_patterns_and_no_stops(self):
        assert set(re.findall(r'AddSignal\("(\w+)"', MQ5)) == {"engulfing", "pin_bar", "inside_bar"}
        assert re.search(r"Buy\(InpLot, _Symbol, 0, 0, 0", MQ5) and re.search(r"Sell\(InpLot, _Symbol, 0, 0, 0", MQ5)   # sl = tp = 0

    def test_tester_ini_is_the_pre_committed_configuration(self):
        ini = s21.tester_ini("EURUSD", "r")
        for line in ("Model=4", "ExecutionMode=0", "Period=H1", "Symbol=EURUSD", "Optimization=0", "Visual=0"):
            assert line in ini.splitlines()


def _mk(n=400, seed=0):
    """A small Python-style signal table: entry times hourly, mixed directions/patterns, some unfiltered."""
    rng = np.random.default_rng(seed)
    t = pd.date_range("2019-03-04 08:00", periods=n, freq="7h")
    d = np.where(rng.random(n) < .5, 1.0, -1.0)
    return pd.DataFrame({"ticker": "EURUSD", "pattern": rng.choice(["engulfing", "pin_bar", "inside_bar"], n), "direction": d,
                         "signal_time": t - pd.Timedelta(hours=1), "entry_time": t, "trend": np.where(rng.random(n) < .6, d, -d),
                         "filtered": False, "entry_open": 1.1, "exit_close": 1.1 + rng.normal(0, 3e-4, n)}).assign(
        filtered=lambda x: x.trend * x.direction > 0, gross_pips=lambda x: x.direction * (x.exit_close - x.entry_open) / 1e-4)


def _ea_from(py, void=None, drop=None, flip_filter=None, shift_entry=None, extra=None, price_off=0.0):
    ea = py.copy()
    ea["void"] = False
    ea["void_reason"] = ""
    ea["entry_fill"] = ea["entry_open"] + ea["direction"] * 1e-5
    ea["exit_fill"] = ea["exit_close"]
    ea["spread_entry_pts"] = 8.0
    ea["spread_exit_pts"] = 8.0
    ea["fill_pips"] = ea["direction"] * (ea["exit_fill"] - ea["entry_fill"]) / 1e-4
    if price_off:
        ea.loc[ea.index[:price_off], "exit_close"] += 5e-4
        ea["gross_pips"] = ea["direction"] * (ea["exit_close"] - ea["entry_open"]) / 1e-4
    if void is not None:
        ea.loc[void, "void"] = True
    if flip_filter is not None:
        ea.loc[flip_filter, "filtered"] = ~ea.loc[flip_filter, "filtered"]
    if shift_entry is not None:
        ea.loc[shift_entry, "entry_time"] += pd.Timedelta(hours=1)
    if drop is not None:
        ea = ea.drop(index=drop)
    if extra is not None:
        ea = pd.concat([ea, extra], ignore_index=True)
    return ea


class TestComparator:
    def test_identical_engines_agree_on_every_gate(self):
        py = _mk()
        v = s21.compare_instrument(py, _ea_from(py), start="2019-01-01")
        assert v["x1_pass"] and v["x2_pass"] and v["x3_pass"] and v["n_py"] == v["n_ea"] == v["n_matched"] and sum(v["mismatch_counts"].values()) == 0
        assert v["median_pips_diff"] == 0 and v["spread_handling_median_pips"] < 0       # fills are worse than bars by about the spread

    def test_every_class_is_detected_and_assigned_once(self):
        py = _mk()
        f = py.index[py.filtered]
        ea = _ea_from(py, void=[f[0]], drop=[f[1]], flip_filter=[f[2]], shift_entry=[f[3]])
        # an EA-only signal Python has no row for
        extra = py.loc[[f[4]]].copy().assign(signal_time=lambda x: x.signal_time + pd.Timedelta(minutes=30), entry_time=lambda x: x.entry_time + pd.Timedelta(minutes=30))
        extra = _ea_from(extra)
        ea = pd.concat([ea, extra], ignore_index=True)
        v = s21.compare_instrument(py, ea, start="2019-01-01")
        c = v["mismatch_counts"]
        assert c["consecutive_gap"] == 1 and c["pattern_definition"] >= 2 and c["d1_alignment"] == 1 and c["entry_timing"] >= 1
        assert sum(c[k] for k in c if k != "price_difference") == len(v["mismatches"])           # each mismatch in exactly one class

    def test_x1_boundary(self):
        py = _mk(1000)
        f = py.index[py.filtered]
        k = int(0.02 * len(f))
        assert s21.compare_instrument(py, _ea_from(py, drop=list(f[:k])), start="2019-01-01")["x1_pass"]
        assert not s21.compare_instrument(py, _ea_from(py, drop=list(f[:k + 6])), start="2019-01-01")["x1_pass"]

    def test_x2_requires_both_shares(self):
        py = _mk(1000)
        f = py.index[py.filtered]
        extra = _ea_from(py.loc[f[:60]].assign(signal_time=lambda x: x.signal_time + pd.Timedelta(minutes=7), entry_time=lambda x: x.entry_time + pd.Timedelta(minutes=7)))
        v = s21.compare_instrument(py, pd.concat([_ea_from(py), extra], ignore_index=True), start="2019-01-01")
        assert v["match_share_py"] == 1.0 and v["match_share_ea"] < 0.95 and not v["x2_pass"]

    def test_x3_median_pips(self):
        py = _mk(1000)
        big = s21.compare_instrument(py, _ea_from(py, price_off=len(py)), start="2019-01-01")
        assert not big["x3_pass"] and big["median_pips_diff"] > 0.1 and big["price_difference_trades"] > 0

    def test_stacked_signals_match_by_multiset(self):
        py = _mk(50)
        dup = pd.concat([py, py.iloc[[0]]], ignore_index=True).assign(filtered=True)
        ea = _ea_from(dup.iloc[:-1].assign(filtered=True))
        v = s21.compare_instrument(dup, ea, start="2019-01-01")
        assert v["n_py"] - v["n_matched"] == 1                                                     # k identical keys vs k-1 -> k-1 matches

    def test_window_restricts_both_sides(self):
        py = _mk()
        ea = _ea_from(py)
        v = s21.compare_instrument(py, ea, start="2020-06-01")
        assert v["n_py"] == v["n_ea"] < len(py[py.filtered])

    def test_void_trades_never_count_as_ea_trades(self):
        py = _mk()
        f = py.index[py.filtered]
        v = s21.compare_instrument(py, _ea_from(py, void=list(f[:5])), start="2019-01-01")
        assert v["n_ea"] == v["n_py"] - 5 and v["n_ea_void"] == 5

    def test_verdict_rules(self):
        py = _mk(1000)
        ok = {s: s21.compare_instrument(py, _ea_from(py), start="2018-01-02") for s in s21.INSTRUMENTS}
        assert s21.verdict(ok) == "AGREE" and s21.verdict(ok, real_ticks=False) == "INCONCLUSIVE"
        bad = dict(ok, USDJPY=s21.compare_instrument(py, _ea_from(py, price_off=len(py)), start="2018-01-02"))
        assert s21.verdict(bad) == "DISAGREE"
        short = {s: dict(v, window_days=100) for s, v in ok.items()}
        assert s21.verdict(short) == "INCONCLUSIVE"
        small = {s: dict(v, n_py=10) for s, v in ok.items()}
        assert s21.verdict(small) == "INCONCLUSIVE"


class TestPythonReferenceIsStudy17Unchanged:
    def test_reference_signals_come_from_study17_functions(self, tmp_path):
        # a tiny synthetic bar set: the comparator's Python side must equal study17.build_trades row for row
        idx = pd.date_range("2024-01-01", periods=24 * 90, freq="h")
        rng = np.random.default_rng(3)
        c = 1.1 + np.cumsum(rng.normal(0, 4e-4, len(idx)))
        h1 = pd.DataFrame({"time": idx, "Open": np.r_[c[0], c[:-1]], "High": c + 2e-4, "Low": c - 2e-4, "Close": c, "Volume": 1})
        d = h1.set_index("time").resample("1D").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).reset_index()
        for name, df in (("EURUSD_H1.csv", h1), ("EURUSD_D1.csv", d)):
            pd.concat([df, df.iloc[[-1]]]).to_csv(tmp_path / name, index=False)     # load_bars drops the final (forming) row
        got = s21.python_signals("EURUSD", str(tmp_path))
        ref = s17.build_trades("EURUSD", s17.load_bars("EURUSD", "H1", str(tmp_path)), s17.load_bars("EURUSD", "D1", str(tmp_path)))
        assert len(got) == len(ref) and (got["entry_time"].values == ref["entry_time"].values).all() and (got["filtered"].values == ref["filtered"].values).all()


class TestReport:
    def test_render_and_status(self, tmp_path):
        py = _mk(1000)
        per = {s: s21.compare_instrument(py, _ea_from(py), start="2018-01-02") for s in s21.INSTRUMENTS}
        r = {"verdict": s21.verdict(per), "per": per, "window_start": s21.WINDOW_START, "window_note": "Whole window covered by real ticks."}
        txt = s21.render(r)
        assert "AGREE" in txt and "Mismatch classes" in txt and "Spread handling" in txt and "does not re-open Study 17" in txt
        assert "not yet run" in s21.readme_status(str(tmp_path))


class TestStoredGapClassification:
    def test_ea_trade_python_excluded_for_missing_stored_bars_is_consecutive_gap(self):
        py = _mk()
        f = py.index[py.filtered]
        row = py.loc[f[5]]
        ea = _ea_from(py.drop(index=[f[5]]).assign(), extra=_ea_from(py.loc[[f[5]]]))
        h1 = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0}, index=pd.date_range("2019-01-01", "2019-12-31", freq="h"))
        h1 = h1.drop(index=[row.signal_time + pd.Timedelta(hours=2)])                       # the stored file lacks a bar the trade needs
        v = s21.compare_instrument(py.drop(index=[f[5]]), ea, start="2019-01-01", h1=h1)
        assert v["mismatch_counts"]["consecutive_gap"] == 1 and v["mismatch_causes"]["stored_bar_gap"] == 1
