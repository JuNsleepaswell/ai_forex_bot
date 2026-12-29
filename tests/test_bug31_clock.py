"""Bug #31: pre-2014-11-24 H1/M15 labels are one hour early.  correct_clock and its validation.

Unit tests use synthetic frames.  Validation tests use the raw files (data/) and the corrected tree (data/bug31_corrected/, built by
src/bug31_rebuild.py) and skip when those are absent.  Thresholds were fixed after looking at the numbers in results/AUDIT.md and the
Bug #31 notes; they are validation checks, not research gates.
"""
import datetime as dt
import os
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import bug31_clock as bc  # noqa: E402

RAW = os.path.join(REPO, "data")
COR = os.path.join(REPO, "data", "bug31_corrected", "data")
HAVE = os.path.exists(os.path.join(COR, "EURUSD_H1.csv")) and os.path.exists(os.path.join(RAW, "EURUSD_H1.csv"))
needs_data = pytest.mark.skipif(not HAVE, reason="raw or corrected H1 data not present (build with src/bug31_rebuild.py)")
ECB = os.path.join(REPO, "results", "bug31", "ecb_eurofxref_2010_2026.csv")
NOISY = ("AUDNZD", "CADCHF", "NZDCAD")      # cross-of-cross rates: narrow bars, rounded synthetic ECB rate, weaker discrimination


def _frame(idx):
    n = len(idx)
    return pd.DataFrame({"Open": 1.0, "High": 1.1, "Low": 0.9, "Close": 1.0, "Volume": np.arange(n) + 1.0}, index=pd.DatetimeIndex(idx, name="time"))


# ------------------------------------------------------------------------------------------- unit
class TestCorrectClock:
    def test_shift_only_before_switch_and_boundary_label_unchanged(self):
        idx = pd.to_datetime(["2014-11-21 21:00", "2014-11-21 22:00", "2014-11-24 00:00", "2014-11-24 01:00"])
        out = bc.correct_clock(_frame(idx), "EURUSD", "H1")
        assert list(out.index) == list(pd.to_datetime(["2014-11-21 22:00", "2014-11-21 23:00", "2014-11-24 00:00", "2014-11-24 01:00"]))

    def test_values_travel_with_their_bars(self):
        f = _frame(pd.to_datetime(["2014-11-20 10:00", "2014-11-20 11:00"]))
        out = bc.correct_clock(f, "GBPUSD", "M15")
        assert (out["Volume"].values == f["Volume"].values).all() and out.index[0] == pd.Timestamp("2014-11-20 11:00")

    def test_saturday_stub_bars_are_dropped_and_counted(self):
        idx = pd.to_datetime(["2012-06-15 21:00", "2012-06-15 22:00", "2012-06-15 23:00"])     # Fri; last label 23 is the dead stub
        out, rep = bc.correct_clock(_frame(idx), "EURUSD", "H1", return_report=True)
        assert list(out.index) == list(pd.to_datetime(["2012-06-15 22:00", "2012-06-15 23:00"]))
        assert rep["n_saturday_stub_dropped"] == 1 and rep["n_shifted"] == 3 and rep["n_out"] == 2

    def test_no_duplicates_or_disorder_at_the_switch(self):
        idx = pd.to_datetime(["2014-11-21 22:00", "2014-11-24 00:00"])
        out = bc.correct_clock(_frame(idx), "USDJPY", "H1")
        assert out.index.is_unique and out.index.is_monotonic_increasing

    def test_xauusd_unchanged(self):
        f = _frame(pd.to_datetime(["2012-01-03 10:00", "2014-11-20 10:00"]))
        assert bc.correct_clock(f, "XAUUSD", "H1").index.equals(f.index)

    def test_us500_excluded_before_2016_not_shifted(self):
        f = _frame(pd.to_datetime(["2013-01-03 10:00", "2015-12-31 23:00", "2016-01-04 01:00"]))
        out, rep = bc.correct_clock(f, "US500", "H1", return_report=True)
        assert list(out.index) == [pd.Timestamp("2016-01-04 01:00")] and rep["n_excluded_pre_2016"] == 2

    def test_h4_d1_and_unknown_pairs_refused(self):
        f = _frame(pd.to_datetime(["2012-01-03 10:00"]))
        for tf in ("H4", "D1"):
            with pytest.raises(ValueError):
                bc.correct_clock(f, "EURUSD", tf)
        with pytest.raises(ValueError):
            bc.correct_clock(f, "USDSEK", "H1")

    def test_input_is_not_mutated(self):
        f = _frame(pd.to_datetime(["2012-01-03 10:00", "2012-01-03 11:00"]))
        before = f.index.copy()
        bc.correct_clock(f, "EURUSD", "H1")
        assert f.index.equals(before)

    def test_rebuild_h4_d1_aggregate_correctly(self):
        idx = pd.date_range("2016-03-07 01:00", periods=23, freq="h")        # a Monday opening at 01:00 (no 00:00 bar)
        h = _frame(idx)
        h["High"] = np.arange(23) + 2.0
        d1, h4 = bc.rebuild_d1(h), bc.rebuild_h4(h)
        assert len(d1) == 1 and d1["Volume"].iloc[0] == h["Volume"].sum() and d1["High"].iloc[0] == 24.0
        assert h4.index[0] == pd.Timestamp("2016-03-07 00:00") and h4["Volume"].iloc[0] == h["Volume"].iloc[:3].sum()   # first H4 bar has 3 H1 bars


# ------------------------------------------------------------------------------------------- validation
def _read(path):
    d = pd.read_csv(path, parse_dates=["time"]).set_index("time").sort_index()
    return d[~d.index.duplicated()]


def _ecb_hit(h, pair, a, b, shift=0):
    import study27_asian_sweep as s27
    e = pd.read_csv(ECB)
    e["EUR"] = 1.0
    x, y = pair[:3], pair[3:]
    rate = (e[y] / e[x])
    dates = pd.to_datetime(e["Date"]).dt.date
    ok = []
    for d, r in zip(dates, rate):
        if not (pd.Timestamp(a).date() <= d < pd.Timestamp(b).date()):
            continue
        utc = dt.datetime(d.year, d.month, d.day, 14, 15, tzinfo=s27.BER).astimezone(dt.timezone.utc).replace(tzinfo=None)
        srv = utc + dt.timedelta(hours=s27.server_offset("always_eu", utc.date()))
        t = pd.Timestamp(srv).floor("h") + pd.Timedelta(hours=shift)
        if t not in h.index:
            continue
        tol = 0.5e-4 * r * (1 if pair.startswith("EUR") else 2)
        bar = h.loc[t]
        ok.append(bar["Low"] - tol <= r <= bar["High"] + tol)
    return float(np.mean(ok))


@needs_data
@pytest.mark.parametrize("pair", bc.VALIDATED_FX)
def test_ecb_hit_rate_at_shift_zero_after_correction(pair):
    h = _read(os.path.join(COR, f"{pair}_H1.csv"))
    pre = _ecb_hit(h, pair, "2010-01-01", "2014-11-24")
    post = _ecb_hit(h, pair, "2015-01-01", "2027-01-01")
    assert post >= 0.95, (pair, post)
    if pair not in NOISY:
        assert pre >= 0.95, (pair, pre)
    else:
        # narrow cross-of-cross bars: strict 0.95 is not reachable even post-switch for the synthetic rate; require clear preference
        # for shift 0 over +-1 hour and a floor of 0.85 (the triangle test below ties these files to the validated majors)
        assert pre >= 0.85 and pre >= max(_ecb_hit(h, pair, "2010-01-01", "2014-11-24", s) for s in (-1, 1)) + 0.05, (pair, pre)


@needs_data
@pytest.mark.parametrize("cross,a,b,op", [("AUDNZD", "AUDUSD", "NZDUSD", "-"), ("NZDCAD", "NZDUSD", "USDCAD", "+"), ("CADCHF", "USDCHF", "USDCAD", "-")])
def test_noisy_crosses_move_in_lockstep_with_validated_majors_in_the_raw_files(cross, a, b, op):
    L = lambda p: np.log(_read(os.path.join(RAW, f"{p}_H1.csv"))["Close"])
    syn = (L(a) - L(b)) if op == "-" else (L(a) + L(b))
    d = pd.concat([L(cross).diff(), syn.diff()], axis=1).dropna()
    d = d[(d.index >= "2011-01-01") & (d.index < "2014-11-20")]
    c0 = d.iloc[:, 0].corr(d.iloc[:, 1])
    cm, cp = d.iloc[:, 0].corr(d.iloc[:, 1].shift(-1)), d.iloc[:, 0].corr(d.iloc[:, 1].shift(1))
    assert c0 >= 0.8 and c0 - max(abs(cm), abs(cp)) >= 0.7, (cross, c0, cm, cp)


@needs_data
@pytest.mark.parametrize("pair", bc.VALIDATED_FX)
def test_friday_last_bar_label_is_23_after_correction(pair):
    import study27_asian_sweep as s27
    h = _read(os.path.join(COR, f"{pair}_H1.csv"))
    t = h.index.to_series()
    last = t.shift(1)[t.diff() > pd.Timedelta(hours=40)]
    last = last[(last.dt.dayofweek == 4) & (last >= "2010-01-10") & (last < "2014-11-24")]
    last = last[[s27.eu_dst(x.date()) == s27.us_dst(x.date()) for x in last]]
    frac = float((last.dt.hour == 23).mean())
    assert frac >= (0.70 if pair == "NZDCAD" else 0.95), (pair, frac)       # NZDCAD's file has data holes before 2015


@needs_data
def test_nfp_peak_hour_is_15_after_correction_for_most_pairs():
    def peak(h):
        r = np.log(h["Close"]).diff().abs()
        r = r[(r.index >= "2011-01-01") & (r.index < "2014-11-24") & (r.index.dayofweek == 4) & (r.index.day <= 7)]
        return int(r.groupby(r.index.hour).mean().idxmax())
    peaks = {p: peak(_read(os.path.join(COR, f"{p}_H1.csv"))) for p in bc.VALIDATED_FX}
    assert sum(v == 15 for v in peaks.values()) >= 11, peaks                # the two noisiest crosses may peak at 16/17
    raw = {p: peak(_read(os.path.join(RAW, f"{p}_H1.csv"))) for p in ("EURUSD", "GBPUSD", "USDJPY")}
    assert all(v == 14 for v in raw.values()), raw                           # and the raw files peak at 14 (the offset)


@needs_data
@pytest.mark.parametrize("pair", ["EURUSD", "GBPUSD", "USDJPY", "AUDNZD", "XAUUSD"])
@pytest.mark.parametrize("tf,fn", [("H4", bc.rebuild_h4), ("D1", bc.rebuild_d1)])
def test_rebuilt_h4_d1_reproduce_the_published_files_exactly_post_switch(pair, tf, fn):
    h1 = _read(os.path.join(RAW, f"{pair}_H1.csv"))
    raw = _read(os.path.join(RAW, f"{pair}_{tf}.csv"))
    a = fn(h1[h1.index >= "2015-02-01"])
    r = raw[(raw.index >= "2015-02-01") & (raw.index <= a.index[-2])]
    j = r.join(a, rsuffix="_a", how="inner")
    assert len(j) == len(r) and len(r) > 2000
    for c in ("Open", "High", "Low", "Close"):
        assert (np.abs(j[c] - j[c + "_a"]) <= 1e-6 * np.maximum(1.0, np.abs(j[c]))).all(), (pair, tf, c)


@needs_data
def test_corrected_hour_profile_matches_post_switch_profile_at_shift_zero():
    def prof(h, a, b):
        r = np.log(h["Close"]).diff().abs()
        r = r[(r.index >= a) & (r.index < b) & r.index.dayofweek.isin([1, 2, 3])]
        return r.groupby(r.index.hour).mean().reindex(range(24)).fillna(0).values
    for p in ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD"):
        h = _read(os.path.join(COR, f"{p}_H1.csv"))
        pre, post = prof(h, "2011-01-01", "2014-10-31"), prof(h, "2015-02-01", "2018-12-31")
        cs = {k: np.corrcoef(np.roll(pre, k), post)[0, 1] for k in (-1, 0, 1)}
        assert cs[0] >= 0.90 and cs[0] - max(cs[-1], cs[1]) >= 0.10, (p, cs)


def test_audusd_live_model_is_retired_even_with_the_trade_flag():
    import subprocess
    sys.path.insert(0, os.path.join(REPO, "src"))
    import live_guard as g
    env = {k: v for k, v in os.environ.items() if k != "AUDUSD_RETIRED_OVERRIDE"}
    r = subprocess.run([sys.executable, os.path.join(REPO, "src", "live_audusd_xgb.py"), g.FLAG, "--dry_run"], capture_output=True,
                       text=True, timeout=180, cwd=REPO, env=env)
    assert r.returncode != 0 and "RETIRED" in (r.stderr + r.stdout)
