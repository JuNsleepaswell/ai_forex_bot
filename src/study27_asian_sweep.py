#!/usr/bin/env python3
"""
study27_asian_sweep.py -- Study 27: Asian-range liquidity sweep at the London open (Test A) and a daily CRT reversal (Test B), 7 instruments, H1/D1.  ONE SCREEN.

Hypothesis ("who loses"): stops resting just beyond the Asian high/low are run at the London open; whoever buys the break (or sells the break down) is
trapped and the price returns into the range.  Test B is the same idea one time-frame up (a daily range sweep that closes back inside the prior day's range).

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No strategy result has been computed.  What WAS looked at before this commit is the bar
clock, not any trade: (1) the server clock of data/study17_demo follows EU daylight saving in EVERY year 2018-2026 (the Study 22 rule, US-until-2022,
puts the London hours one hour out in the weeks when US and EU daylight saving differ, pre-2022); (2) the H1 tick-volume profile by London hour; (3) the ECB
EUR/USD reference rate against the EURUSD H1 bars.  Those three checks are re-run by the implementation and printed in FINDINGS; the pass requirements are in
the constants below.  The implementation is added in a LATER commit; tests/test_study27_asian_sweep.py fails if the constants block changes after the gates
commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; committed BEFORE any strategy result)
# =============================================================================================

# ---- data and clock -----------------------------------------------------------------------------------------------
INSTRUMENTS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD", "XAUUSD")
DATA_DIR_REL = "data/study17_demo"          # {T}_H1.csv, {T}_D1.csv; the final row of each file (bar still forming at the pull) is dropped, as in Study 17
SAMPLE_START = "2018-01-02"
SAMPLE_END = "2026-12-14"                   # last complete London date in the files
# Server clock -> UTC: server = UTC+3 from the last Sunday of March to the day before the last Sunday of October (EU daylight saving), else UTC+2, in EVERY year.
# UTC -> London local time with the tz database (Europe/London).  A London day can therefore have 23 or 25 hours; all windows below are taken in ABSOLUTE time
# from the London-local wall-clock instants, so those days are handled, not skipped.
CLOCK_RULE = "always_eu"
LONDON_TZ = "Europe/London"
# Clock validation (re-run in FINDINGS; if ANY requirement fails the study is INVALID and no verdict is issued):
#  V1 (activity): pooled normalised H1 tick volume of the six FX pairs (XAUUSD excluded, its hours differ), Monday-Friday, by London hour.  For EACH calendar year
#     2018-2026, restricted to the days when the US and EU summer rules differ (the gap weeks): volume(07:00)/volume(06:00) >= ACT_R07_MIN, and
#     volume(08:00)/volume(07:00) >= ACT_R08_MIN in at least ACT_R08_MIN_YEARS of the 9 years.  (07:00 London is the Frankfurt open, the first and largest step;
#     08:00 London is the second step.  The first draft of this check used "the largest step is at 07:00", which is fragile in 2026 because 04:00 is a trough.)
#  V2 (no season shift): the same step at 07:00 is >= ACT_R07_MIN in BOTH the EU-summer half and the EU-winter half of the sample.
#  V3 (external, ECB): the ECB EUR/USD euro foreign exchange reference rate (published daily; set at 14:10 CET, taken as 14:15 Europe/Berlin local time) lies within the
#     EURUSD H1 bar covering that instant (high-low range, widened by ECB_TOL for the rate's 4-decimal rounding) on >= ECB_MIN_HIT of the days, and the hit rate with
#     the bar shifted by -1 hour AND by +1 hour is each at least ECB_SHIFT_MIN_GAP lower.  Reported only: the same with the open-close range, and the same under the
#     Study 22 rule and under the always-US rule.
ACT_R07_MIN = 1.20
ACT_R08_MIN = 1.00
ACT_R08_MIN_YEARS = 8
ECB_FILE = "results/study27/ecb_eurusd.csv"
ECB_SOURCE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip (column USD, 2018-01-02 onward; ECB euro foreign exchange reference rates)"
ECB_LOCAL_TIME = "14:15"
ECB_TZ = "Europe/Berlin"
ECB_TOL = 0.00005
ECB_MIN_HIT = 0.95
ECB_SHIFT_MIN_GAP = 0.20
VALIDATION_MUST_PASS = True

# ---- Test A: Asian range sweep at the London open -------------------------------------------------------------------
ASIAN_START_H = 0                           # London wall-clock hours; the Asian range = high/low of the H1 bars that START in [00:00, 07:00)
ASIAN_END_H = 7
SWEEP_START_H = 7                           # a sweep bar STARTS in [07:00, 10:00) London
SWEEP_END_H = 10
EXIT_H = 16                                 # time exit at the OPEN of the H1 bar that starts at 16:00 London
# Sweep = High > Asian high (or Low < Asian low) AND Close back inside [Asian low, Asian high].  A bar that does both (above the high and below the low)
# is not a sweep (ambiguous); scanning continues with the next bar.  The FIRST sweep bar of the day sets the trade; one trade per instrument per London day.
# Missing bars: the day is skipped (reason counted) if any H1 bar of the Asian window, the entry bar (the next consecutive hour) or the 16:00 bar is missing.
# Trade: fade (short after an upside sweep, long after a downside sweep), entry at the OPEN of the next bar.  Stop = the sweep bar's extreme beyond the range
# +/- STOP_BUFFER_RT_COSTS round-trip costs (see below), target = the opposite side of the Asian range.  The stop and the target are checked on every bar from the
# ENTRY bar through the 15:00 bar.  Stop and target in the same bar: the stop is assumed hit first.  A stop fills at the worse of the stop and the bar open
# (gaps); a target fills at the better of the target and the bar open.  If the entry open is already beyond the stop or at/beyond the target the day is skipped
# (reason counted).  Otherwise exit at the 16:00 open.
STOP_BUFFER_RT_COSTS = 1.0

# ---- Test B: CRT on D1 --------------------------------------------------------------------------------------------------
# D1 bar = the file's D1 bar (server date).  "Yesterday" = the previous D1 bar in the file.  Today sweeps up if High > yesterday's High and yesterday's Low <=
# Close <= yesterday's High; sweeps down if Low < yesterday's Low and the same close condition; both sides in one bar = no signal.  Trade the reversal at the OPEN of the
# NEXT D1 bar: short after an up-sweep, long after a down-sweep.  Stop = today's extreme +/- STOP_BUFFER_RT_COSTS round-trip costs; target = the opposite side of
# yesterday's range.  Checked on D1 bars from the entry bar; same-bar stop and target: stop first; same gap fills as Test A; if the entry open is already beyond the
# stop or at/beyond the target the signal is skipped.  Max hold: the CLOSE of the 5th D1 bar counting the entry bar as the 1st.  A new signal is ignored while a
# position in that instrument is open (no overlap).
B_MAX_HOLD_BARS = 5

# ---- sizing and costs (both tests) -----------------------------------------------------------------------------------------
# Every trade is sized so that its RANGE (Test A: the Asian range; Test B: yesterday's D1 range) equals ONE unit; P&L is in range units, so the seven instruments are
# commensurate.  Net P&L per trade in price terms = direction * (exit - entry) - cost_price, divided by the range.
# cost_price = Study 17 median round-trip spread (Study 13a measured, broker points x point size) + commission.  Commission = COMMISSION_USD_PER_LOT_RT per 1 lot round
# trip (Study 23 measured it on three pairs; applied to ALL seven, including XAUUSD, as an ASSUMPTION), converted to price units by lot size and, for the pairs whose quote
# currency is not USD (USDJPY, USDCAD), by the entry price: commission_price = USD / lot_units (USD-quote pairs and XAUUSD) or USD * entry / lot_units.
# Study 13a CAVEAT: the spreads come from a prop-firm evaluation account (execution likely simulated), the bars from MetaQuotes-Demo; neither is a retail broker's live pricing.
RT_COST_POINTS = {"EURUSD": 6.00, "GBPUSD": 6.87, "USDJPY": 9.29, "AUDUSD": 6.72, "USDCAD": 10.66, "NZDUSD": 6.85, "XAUUSD": 519.28}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3, "AUDUSD": 1e-5, "USDCAD": 1e-5, "NZDUSD": 1e-5, "XAUUSD": 1e-2}
COMMISSION_USD_PER_LOT_RT = 4.00
LOT_UNITS = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "USDJPY": 100_000.0, "AUDUSD": 100_000.0, "USDCAD": 100_000.0, "NZDUSD": 100_000.0, "XAUUSD": 100.0}
QUOTE_NOT_USD = ("USDJPY", "USDCAD")
# Test A is intraday (exit 16:00 London, before the 17:00 New York roll): no swap.  Test B financing: calendar days held = exit date - entry date + 1, pro rata /365, at the
# Study 17 / Study 14 convention: (direction * carry_differential_pa - markup_pa) / 100 of notional, carry from the Study 17 policy-rate loader (month-end of the entry
# month, X/USD convention, USD-base pairs opposite sign, XAUUSD carry 0, a missing month = 0), markup_pa = the Study 14 median G10 swap mark-up.  Triple-Wednesday
# rollover is not modelled (pro rata).  Converted to range units with the entry price.
ANN_DAYS = 252

# ---- gates, per test, pooled across the seven instruments ---------------------------------------------------------------------
# G1: mean net P&L per trade > 0 with t >= GATE_G1_MIN_T (t = mean / (sd / sqrt(n)), trades treated as independent; the day-clustered t is report-only).
# G2: net Sharpe > GATE_G2_NET_SHARPE.  Daily series = sum over instruments of the net P&L of trades EXITING that date (London date for A, server date for B), zero on
#     days without a trade, over Monday-Friday dates SAMPLE_START..SAMPLE_END; Sharpe = mean / sd * sqrt(ANN_DAYS).
# G3: total net P&L > 0 in at least GATE_G3_MIN_POSITIVE of the N_SUBPERIODS sub-periods (by exit date).
# G4: net Sharpe > 0 over RECENT_START..SAMPLE_END.
# G5: net Sharpe beats the GATE_G5_PERCENTILE-th percentile of NULL_DRAWS random-direction draws.  Null: the SAME trades (same instrument, day, entry bar, entry price), each
#     trade's direction drawn +/-1 with probability 1/2; the stop and target distances (from the entry price) and the exit rule are the real trade's, mirrored to the other
#     side when the direction flips; same costs.  Seed NULL_SEED.
# A test with fewer than MIN_TRADES_PER_TEST trades is NOT EVALUABLE: all its gates fail.
# CLOSING RULE: a test is KILLED if G1, G4 or G5 fails.  Otherwise it SURVIVES THIS SCREEN (G2 and G3 are reported and can only soften, not kill).
TESTS = ("A", "B")
GATES = ("G1", "G2", "G3", "G4", "G5")
GATES_THAT_KILL = ("G1", "G4", "G5")
GATE_G1_MIN_T = 2.0
GATE_G2_NET_SHARPE = 0.5
GATE_G3_MIN_POSITIVE = 2
SUBPERIODS = (("2018-2020", "2018-01-01", "2020-12-31"), ("2021-2023", "2021-01-01", "2023-12-31"), ("2024-2026", "2024-01-01", "2026-12-14"))
N_SUBPERIODS = len(SUBPERIODS)
RECENT_START = "2023-01-01"
GATE_G5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 27
MIN_TRADES_PER_TEST = 200
GATES_COUNTED_IN_TALLY = len(GATES) * len(TESTS)    # 10: each gate is a separate test of a separate hypothesis; counted in results/gate_registry.csv even if killed

# ---- report-only (never gates) --------------------------------------------------------------------------------------------
# Win rate vs average win / average loss size (per test); the BREAKOUT (continuation) direction on exactly the same triggers (mirrored stop/target geometry, same costs) with
# its mean, t and net Sharpe; per-instrument results; the day-clustered t; per-reason skip counts; the validation numbers V1-V3.
OUT_DIR = "results/study27"


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study27_asian_sweep.py)
# =============================================================================================
import datetime as dt  # noqa: E402
import json  # noqa: E402
from collections import Counter  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

LON = ZoneInfo(LONDON_TZ)
NY = ZoneInfo("America/New_York")
BER = ZoneInfo(ECB_TZ)
HOUR_NS = 3_600_000_000_000
STUDY22_SWITCH = dt.date(2022, 6, 30)
AMENDMENTS = [
    ("2026-12-17", "Order of events, for the record: the clock investigation (activity profile by London hour, then the ECB comparison) was done BEFORE the gates commit and "
                   "before any trade was built or any P&L computed.  ECB_SHIFT_MIN_GAP = 0.20 was fixed before the ECB comparison was run, but after the activity analysis had "
                   "shown the Study 22 clock rule to be wrong in the US/EU gap weeks before 2022."),
]


# --------------------------------------------------------------------------- data ---------------------------------------
def data_dir() -> str:
    env = os.environ.get("AI_FOREX_DATA_DIR")
    if env:
        return env
    local = os.path.join(REPO, DATA_DIR_REL)
    return local if os.path.isdir(local) else os.path.join(os.path.dirname(REPO), "ai_forex_bot", DATA_DIR_REL)


def load_bars(ticker: str, kind: str, directory: str | None = None) -> pd.DataFrame:
    p = os.path.join(directory or data_dir(), f"{ticker}_{kind}.csv")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    df = df.iloc[:-1]                                   # the final row is the bar still forming at the pull (Study 17 AMENDMENT)
    cols = ["Open", "High", "Low", "Close"] + (["Volume"] if "Volume" in df.columns else [])
    df = df[cols].astype(float)
    return df[(df.index >= pd.Timestamp(SAMPLE_START)) & (df.index < pd.Timestamp(SAMPLE_END) + pd.Timedelta(days=1))]


# --------------------------------------------------------------------------- clock ---------------------------------------
def eu_dst(d: dt.date) -> bool:
    def last_sun(m):
        x = dt.date(d.year, m, 31)
        return x - dt.timedelta(days=(x.weekday() + 1) % 7)
    return last_sun(3) <= d < last_sun(10)


def us_dst(d: dt.date) -> bool:
    return dt.datetime(d.year, d.month, d.day, 12, tzinfo=NY).dst() != dt.timedelta(0)


def server_offset(rule: str, d: dt.date) -> int:
    """Server clock minus UTC (hours) on server date d."""
    if rule == "always_eu":
        return 3 if eu_dst(d) else 2
    if rule == "always_us":
        return 3 if us_dst(d) else 2
    if rule == "study22":
        return (3 if us_dst(d) else 2) if d <= STUDY22_SWITCH else (3 if eu_dst(d) else 2)
    raise ValueError(rule)


def server_to_utc(idx: pd.DatetimeIndex, rule: str = CLOCK_RULE) -> pd.DatetimeIndex:
    days = pd.Series(idx.normalize())
    m = {u: server_offset(rule, u.date()) for u in days.unique()}
    return idx - pd.to_timedelta(days.map(m).values, unit="h")


def to_london(idx: pd.DatetimeIndex, rule: str = CLOCK_RULE) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(server_to_utc(idx, rule)).tz_localize("UTC").tz_convert(LON)


def utc_ns(idx: pd.DatetimeIndex, rule: str = CLOCK_RULE) -> np.ndarray:
    return server_to_utc(idx, rule).values.astype("datetime64[ns]").astype(np.int64)


def london_instant(day: pd.Timestamp, hour: int) -> int:
    """UTC nanoseconds of the London wall-clock instant day hour:00."""
    return pd.Timestamp(dt.datetime(day.year, day.month, day.day, hour, 0), tz=LON).value


def roll_weekend(d: pd.Timestamp) -> pd.Timestamp:
    d = pd.Timestamp(d).normalize()
    return d - pd.Timedelta(days=1 if d.weekday() == 5 else 2 if d.weekday() == 6 else 0)


# --------------------------------------------------------------------------- costs and simulation ---------------------------------------
def cost_price(tk: str, entry: float) -> tuple:
    """(total, spread, commission) round-trip cost in PRICE units."""
    spread = RT_COST_POINTS[tk] * POINT_SIZE[tk]
    comm = COMMISSION_USD_PER_LOT_RT / LOT_UNITS[tk] * (entry if tk in QUOTE_NOT_USD else 1.0)
    return spread + comm, spread, comm


def sim(O, H, L, i0, i_last, d, entry, sd, td, fallback):
    """Scan bars i0..i_last.  d = +1 long / -1 short; stop at entry - d*sd, target at entry + d*td.  Same bar: stop first.  Stop fills at the worse of stop and bar open,
    target at the better of target and bar open.  Returns (exit price, exit bar index or None for the time exit, reason)."""
    stop, target = entry - d * sd, entry + d * td
    for i in range(i0, i_last + 1):
        if d > 0:
            hs, ht = L[i] <= stop, H[i] >= target
        else:
            hs, ht = H[i] >= stop, L[i] <= target
        if hs:
            return (min(stop, O[i]) if d > 0 else max(stop, O[i])), i, "stop"
        if ht:
            return (max(target, O[i]) if d > 0 else min(target, O[i])), i, "target"
    return fallback, None, "time"


# --------------------------------------------------------------------------- Test A ---------------------------------------
def build_a(tk: str, h1: pd.DataFrame) -> tuple:
    idx = h1.index
    lon = to_london(idx)
    u = utc_ns(idx)
    O, H, L, C = (h1[c].to_numpy(float) for c in ("Open", "High", "Low", "Close"))
    days = pd.DatetimeIndex(lon.tz_localize(None).normalize().unique())
    buf = RT_COST_POINTS[tk] * POINT_SIZE[tk] * STOP_BUFFER_RT_COSTS
    skips, rows = Counter(), []
    for D in days:
        if D.dayofweek >= 5 or D < pd.Timestamp(SAMPLE_START) or D > pd.Timestamp(SAMPLE_END):
            continue
        t0, t1, t2, tx = (london_instant(D, h) for h in (ASIAN_START_H, ASIAN_END_H, SWEEP_END_H, EXIT_H))
        i0, i1, k2 = (int(np.searchsorted(u, t, "left")) for t in (t0, t1, t2))
        if i1 - i0 != (t1 - t0) // HOUR_NS:
            skips["asian_incomplete"] += 1
            continue
        hi, lo = H[i0:i1].max(), L[i0:i1].min()
        rng = hi - lo
        if not rng > 0:
            skips["zero_range"] += 1
            continue
        j = None
        for k in range(i1, k2):
            up, dn = H[k] > hi, L[k] < lo
            if up and dn:
                skips["both_sides_bar"] += 1
                continue
            if (up or dn) and lo <= C[k] <= hi:
                j = k
                break
        if j is None:
            skips["no_sweep"] += 1
            continue
        if j + 1 >= len(u) or u[j + 1] != u[j] + HOUR_NS:
            skips["entry_bar_missing"] += 1
            continue
        e = int(np.searchsorted(u, tx, "left"))
        if e >= len(u) or u[e] != tx:
            skips["exit_bar_missing"] += 1
            continue
        up = H[j] > hi
        d = -1 if up else 1
        extreme = H[j] if up else L[j]
        stop = extreme + buf if up else extreme - buf
        target = lo if up else hi
        entry = O[j + 1]
        if (d < 0 and (entry >= stop or entry <= target)) or (d > 0 and (entry <= stop or entry >= target)):
            skips["bad_geometry"] += 1
            continue
        r = {"ticker": tk, "test": "A", "direction": d, "entry": entry, "sd": abs(entry - stop), "td": abs(entry - target), "rng": rng}
        tot = cost_price(tk, entry)[0]
        for suf, dd in (("", d), ("_m", -d)):
            px, xi, why = sim(O, H, L, j + 1, e - 1, dd, entry, r["sd"], r["td"], O[e])
            r.update({f"gross{suf}": dd * (px - entry) / rng, f"cost{suf}": tot / rng, f"fin{suf}": 0.0, f"net{suf}": (dd * (px - entry) - tot) / rng,
                      f"reason{suf}": why, f"day{suf}": D})
        rows.append(r)
    return pd.DataFrame(rows), skips


# --------------------------------------------------------------------------- Test B ---------------------------------------
def carry_for(tk: str, entry_date, carry_sig, s17) -> float:
    """Study 17 convention: carry differential (% pa, X/USD convention x sign) at the month-end of the entry month; XAUUSD = 0.  NaN if the month is missing."""
    if carry_sig is None or s17 is None or tk not in s17.CARRY_CCY:
        return 0.0
    ccy = s17.CARRY_CCY[tk]
    if ccy not in carry_sig.columns:
        return 0.0
    me = pd.Timestamp(entry_date).normalize() + pd.offsets.MonthEnd(0)
    v = carry_sig[ccy].reindex([me]).iloc[0]
    return float("nan") if pd.isna(v) else float(v) * s17.CARRY_SIGN[tk]


def build_b(tk: str, d1: pd.DataFrame, carry_sig=None, markup_pa: float = 0.0, s17=None) -> tuple:
    idx = d1.index
    O, H, L, C = (d1[c].to_numpy(float) for c in ("Open", "High", "Low", "Close"))
    n = len(d1)
    buf = RT_COST_POINTS[tk] * POINT_SIZE[tk] * STOP_BUFFER_RT_COSTS
    skips, rows, busy = Counter(), [], -1
    for i in range(1, n - 1):
        up, dn = H[i] > H[i - 1], L[i] < L[i - 1]
        if up and dn:
            skips["both_sides_bar"] += 1
            continue
        if not ((up or dn) and L[i - 1] <= C[i] <= H[i - 1]):
            continue
        k = i + 1
        if k <= busy:
            skips["overlap_ignored"] += 1
            continue
        last = k + B_MAX_HOLD_BARS - 1
        if last > n - 1:
            skips["hold_incomplete_end_of_data"] += 1
            continue
        rng = H[i - 1] - L[i - 1]
        if not rng > 0:
            skips["zero_range"] += 1
            continue
        d = -1 if up else 1
        extreme = H[i] if up else L[i]
        stop = extreme + buf if up else extreme - buf
        target = L[i - 1] if up else H[i - 1]
        entry = O[k]
        if (d < 0 and (entry >= stop or entry <= target)) or (d > 0 and (entry <= stop or entry >= target)):
            skips["bad_geometry"] += 1
            continue
        r = {"ticker": tk, "test": "B", "direction": d, "entry": entry, "sd": abs(entry - stop), "td": abs(entry - target), "rng": rng}
        carry = carry_for(tk, idx[k], carry_sig, s17)
        r["carry_missing"] = bool(np.isnan(carry))
        carry = 0.0 if np.isnan(carry) else carry
        tot = cost_price(tk, entry)[0]
        for suf, dd in (("", d), ("_m", -d)):
            px, xi, why = sim(O, H, L, k, last, dd, entry, r["sd"], r["td"], C[last])
            xi = last if xi is None else xi
            days_held = (idx[xi].normalize() - idx[k].normalize()).days + 1
            fin = (dd * carry - markup_pa) / 100.0 * days_held / 365.0 * entry
            r.update({f"gross{suf}": dd * (px - entry) / rng, f"cost{suf}": tot / rng, f"fin{suf}": fin / rng,
                      f"net{suf}": (dd * (px - entry) - tot + fin) / rng, f"reason{suf}": why, f"day{suf}": roll_weekend(idx[xi]), f"hold_days{suf}": days_held})
            if suf == "":
                busy = xi
        rows.append(r)
    return pd.DataFrame(rows), skips


# --------------------------------------------------------------------------- statistics ---------------------------------------
def sharpe(a) -> float:
    a = np.asarray(a, float)
    sd = a.std(ddof=1) if len(a) > 1 else 0.0
    return float(a.mean() / sd * np.sqrt(ANN_DAYS)) if sd > 0 else float("nan")


def tstat(a) -> float:
    a = np.asarray(a, float)
    sd = a.std(ddof=1) if len(a) > 1 else 0.0
    return float(a.mean() / (sd / np.sqrt(len(a)))) if sd > 0 else float("nan")


def daily_series(days, vals, idx: pd.DatetimeIndex) -> np.ndarray:
    pos = idx.get_indexer(pd.DatetimeIndex(days).normalize())
    ok = pos >= 0
    return np.bincount(pos[ok], weights=np.asarray(vals, float)[ok], minlength=len(idx))


def null_sharpes(tr: pd.DataFrame, idx: pd.DatetimeIndex, draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> np.ndarray:
    pos = idx.get_indexer(pd.DatetimeIndex(tr["day"]).normalize())
    pos_m = idx.get_indexer(pd.DatetimeIndex(tr["day_m"]).normalize())
    net, net_m = tr["net"].to_numpy(float), tr["net_m"].to_numpy(float)
    rng = np.random.default_rng(seed)
    bits = rng.random((draws, len(tr))) < 0.5
    out = np.empty(draws)
    for r in range(draws):
        b = bits[r]
        p = np.where(b, pos, pos_m)
        v = np.where(b, net, net_m)
        ok = p >= 0
        out[r] = sharpe(np.bincount(p[ok], weights=v[ok], minlength=len(idx)))
    return out


def trade_stats(tr: pd.DataFrame, col: str = "net") -> dict:
    v = tr[col].to_numpy(float)
    if len(v) == 0:
        return {"n": 0}
    w, l = v[v > 0], v[v <= 0]
    byday = tr.groupby("day")[col].sum().to_numpy(float)
    return {"n": int(len(v)), "mean": float(v.mean()), "t": tstat(v), "win_rate": float((v > 0).mean()), "avg_win": float(w.mean()) if len(w) else float("nan"),
            "avg_loss": float(l.mean()) if len(l) else float("nan"), "payoff": float(w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else float("nan"),
            "breakeven_win_rate": float(-l.mean() / (w.mean() - l.mean())) if len(w) and len(l) and w.mean() > l.mean() else float("nan"), "t_day_clustered": tstat(byday)}


def evaluate_test(tr: pd.DataFrame, idx: pd.DatetimeIndex) -> dict:
    n = len(tr)
    out = {"n_trades": int(n), "evaluable": bool(n >= MIN_TRADES_PER_TEST)}
    if n == 0:
        out["gates"] = {g: {"pass": False} for g in GATES}
        out["verdict"] = "KILLED"
        out["killed_by"] = list(GATES_THAT_KILL)
        return out
    ser = daily_series(tr["day"], tr["net"].to_numpy(float), idx)
    gser = daily_series(tr["day"], tr["gross"].to_numpy(float), idx)
    st = trade_stats(tr)
    rec = idx >= pd.Timestamp(RECENT_START)
    subs = []
    for lab, a, b in SUBPERIODS:
        m = (idx >= pd.Timestamp(a)) & (idx <= pd.Timestamp(b))
        subs.append({"label": lab, "net_total": float(ser[m].sum()), "net_sharpe": sharpe(ser[m])})
    null = null_sharpes(tr, idx)
    p95 = float(np.nanpercentile(null, GATE_G5_PERCENTILE))
    sh = sharpe(ser)
    ev = out["evaluable"]
    npos = int(sum(s["net_total"] > 0 for s in subs))
    sh_rec = sharpe(ser[rec])
    g = {"G1": {"mean": st["mean"], "t": st["t"], "pass": bool(ev and st["mean"] > 0 and st["t"] >= GATE_G1_MIN_T)},
         "G2": {"net_sharpe": sh, "pass": bool(ev and sh > GATE_G2_NET_SHARPE)},
         "G3": {"subperiods": subs, "n_positive": npos, "pass": bool(ev and npos >= GATE_G3_MIN_POSITIVE)},
         "G4": {"net_sharpe_recent": sh_rec, "pass": bool(ev and sh_rec > 0)},
         "G5": {"net_sharpe": sh, "null_p95": p95, "null_median": float(np.nanmedian(null)), "pctile": float((null[np.isfinite(null)] < sh).mean() * 100),
                "pass": bool(ev and sh > p95)}}
    out.update({"gates": g, "stats": st, "gross_sharpe": sharpe(gser), "mean_gross": float(tr["gross"].mean()), "mean_cost": float(tr["cost"].mean()),
                "mean_fin": float(tr["fin"].mean())})
    out["killed_by"] = [k for k in GATES_THAT_KILL if not g[k]["pass"]]
    out["verdict"] = "KILLED" if out["killed_by"] else "SURVIVES THIS SCREEN"
    cont = tr.assign(net=tr["net_m"], day=tr["day_m"])
    cser = daily_series(cont["day"], cont["net"].to_numpy(float), idx)
    out["continuation"] = {**trade_stats(cont), "net_sharpe": sharpe(cser), "mean_gross": float(tr["gross_m"].mean())}
    out["per_instrument"] = {t: {**trade_stats(x), "net_total": float(x["net"].sum()), "mean_cost": float(x["cost"].mean()), "mean_gross": float(x["gross"].mean())}
                             for t, x in tr.groupby("ticker")}
    out["exit_reasons"] = {k: int(v) for k, v in tr["reason"].value_counts().items()}
    return out


# --------------------------------------------------------------------------- clock validation ---------------------------------------
def v1_v2(h1s: dict, rule: str = CLOCK_RULE) -> dict:
    fr = []
    for t, d in h1s.items():
        if t == "XAUUSD":
            continue
        lon = to_london(d.index, rule)
        x = pd.DataFrame({"v": d["Volume"].to_numpy() / d["Volume"].mean(), "hour": lon.hour, "dow": lon.dayofweek, "year": lon.year,
                          "date": lon.tz_localize(None).normalize()})
        fr.append(x[x["dow"] < 5])
    x = pd.concat(fr)
    dates = pd.Series(x["date"].unique())
    gapset = set(dates[dates.map(lambda d: eu_dst(d.date()) != us_dst(d.date())).values])
    x["gap"] = x["date"].isin(gapset)
    x["eu_summer"] = x["date"].map(lambda d: eu_dst(d.date()))

    def steps(g):
        p = g.groupby("hour")["v"].mean()
        return float(p[7] / p[6]), float(p[8] / p[7])
    years = []
    for y, g in x[x["gap"]].groupby("year"):
        r7, r8 = steps(g)
        years.append({"year": int(y), "r07": r7, "r08": r8, "days": int(g["date"].nunique())})
    seasons = {("summer" if s else "winter"): steps(g)[0] for s, g in x.groupby("eu_summer")}
    v1 = bool(len(years) == 9 and all(r["r07"] >= ACT_R07_MIN for r in years) and sum(r["r08"] >= ACT_R08_MIN for r in years) >= ACT_R08_MIN_YEARS)
    v2 = bool(len(seasons) == 2 and all(v >= ACT_R07_MIN for v in seasons.values()))
    return {"years": years, "seasons_r07": seasons, "v1_pass": v1, "v2_pass": v2}


def load_ecb(path: str | None = None) -> pd.DataFrame:
    e = pd.read_csv(path or os.path.join(REPO, ECB_FILE)).dropna()
    e["date"] = pd.to_datetime(e["TIME_PERIOD"]).dt.date
    e["rate"] = e["OBS_VALUE"].astype(float)
    return e[["date", "rate"]].sort_values("date").reset_index(drop=True)


def ecb_hits(eurusd_h1: pd.DataFrame, ecb: pd.DataFrame, rule: str, shift_h: int = 0) -> dict:
    hh, mm = (int(x) for x in ECB_LOCAL_TIME.split(":"))
    hl, oc, found = [], [], 0
    for d, r in zip(ecb["date"], ecb["rate"]):
        utc = dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=BER).astimezone(dt.timezone.utc).replace(tzinfo=None)
        srv = utc + dt.timedelta(hours=server_offset(rule, utc.date()))
        bar = pd.Timestamp(srv).floor("h") + pd.Timedelta(hours=shift_h)
        if bar not in eurusd_h1.index:
            continue
        b = eurusd_h1.loc[bar]
        found += 1
        hl.append(b["Low"] - ECB_TOL <= r <= b["High"] + ECB_TOL)
        oc.append(min(b["Open"], b["Close"]) - ECB_TOL <= r <= max(b["Open"], b["Close"]) + ECB_TOL)
    return {"days": int(len(ecb)), "bars_found": int(found), "hit_highlow": float(np.mean(hl)) if hl else float("nan"),
            "hit_open_close": float(np.mean(oc)) if oc else float("nan")}


def v3(eurusd_h1: pd.DataFrame, ecb: pd.DataFrame) -> dict:
    res = {f"{rule}|{s}": ecb_hits(eurusd_h1, ecb, rule, s) for rule in ("always_eu", "study22", "always_us") for s in ((-1, 0, 1) if rule == "always_eu" else (0,))}
    h0, hm, hp = (res[f"always_eu|{s}"]["hit_highlow"] for s in (0, -1, 1))
    ok = bool(h0 >= ECB_MIN_HIT and h0 - hm >= ECB_SHIFT_MIN_GAP and h0 - hp >= ECB_SHIFT_MIN_GAP)
    sub = ecb[[(pd.Timestamp(d) <= pd.Timestamp(STUDY22_SWITCH)) and (eu_dst(d) != us_dst(d)) for d in ecb["date"]]]
    gapd = {rule: ecb_hits(eurusd_h1, sub, rule, 0) for rule in ("always_eu", "study22", "always_us")}
    return {"hits": res, "gap_days_pre_2022": gapd, "v3_pass": ok}


def validate_clock(h1s: dict, ecb: pd.DataFrame) -> dict:
    a = v1_v2(h1s)
    b = v3(h1s["EURUSD"], ecb)
    return {**a, **b, "all_pass": bool(a["v1_pass"] and a["v2_pass"] and b["v3_pass"])}


# --------------------------------------------------------------------------- run ---------------------------------------
def run_all(h1s: dict, d1s: dict, carry_sig=None, markup_pa: float = 0.0, s17=None, ecb: pd.DataFrame | None = None, validate: bool = True) -> dict:
    idx = pd.bdate_range(SAMPLE_START, SAMPLE_END)
    val = validate_clock(h1s, ecb) if validate else {"all_pass": True, "skipped": True}
    ta, sa, tb, sb = [], {}, [], {}
    for t in INSTRUMENTS:
        a, s = build_a(t, h1s[t])
        ta.append(a)
        sa[t] = dict(s)
        b, s = build_b(t, d1s[t], carry_sig, markup_pa, s17)
        tb.append(b)
        sb[t] = dict(s)
    A, B = pd.concat(ta, ignore_index=True), pd.concat(tb, ignore_index=True)
    res = {"validation": val, "tests": {}, "skips": {"A": sa, "B": sb}, "idx_n": int(len(idx)), "invalid": bool(VALIDATION_MUST_PASS and not val["all_pass"])}
    for name, tr in (("A", A), ("B", B)):
        res["tests"][name] = evaluate_test(tr, idx)
    res["carry_missing_share_B"] = float(B["carry_missing"].mean()) if len(B) else 0.0
    res["_trades"] = {"A": A, "B": B}
    return res


# --------------------------------------------------------------------------- report ---------------------------------------
def _f(x, nd=3, sign=True):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:{'+' if sign else ''}.{nd}f}"


def render(r: dict) -> str:
    v = r["validation"]
    L = ["# Study 27 -- Asian-range liquidity sweep at the London open (Test A) and daily CRT reversal (Test B)", "",
         "Generated by `src/study27_asian_sweep.py` from `data/study17_demo` (H1 and D1, 7 instruments, MetaQuotes-Demo).  Every number below is generated.  "
         "One screen: a test is KILLED if G1, G4 or G5 fails.  Gates are in the constants block of the source file, committed before any result.", ""]
    if r["invalid"]:
        L += ["## STUDY INVALID -- the clock validation failed; no verdict is issued", ""]
    else:
        L += ["## Verdicts", ""]
        for t, nm in (("A", "Test A (Asian sweep, London open, H1)"), ("B", "Test B (CRT, D1)")):
            x = r["tests"][t]
            L.append(f"- **{nm}: {x['verdict']}**" + (f" (failed: {', '.join(x['killed_by'])})" if x.get("killed_by") else "") + f" -- {x['n_trades']} trades")
        L.append("")
    L += ["## Clock validation (re-run on the data)", "",
          f"Rule: server = UTC+3 in EU summer time, else UTC+2, every year; London local time from the tz database.  Requirements are in the constants block.  **All pass: {v['all_pass']}**", "",
          f"V1 (activity steps in the US/EU gap weeks, six FX pairs): r07 >= {ACT_R07_MIN} in every year and r08 >= {ACT_R08_MIN} in >= {ACT_R08_MIN_YEARS} of 9: **{'PASS' if v['v1_pass'] else 'FAIL'}**", "",
          "| year | gap days | vol(07)/vol(06) | vol(08)/vol(07) |", "|---|---|---|---|"]
    L += [f"| {y['year']} | {y['days']} | {y['r07']:.2f} | {y['r08']:.2f} |" for y in v.get("years", [])]
    L += ["", f"V2 (07:00 step in both seasons, >= {ACT_R07_MIN}): " + ", ".join(f"{k} {x:.2f}" for k, x in v.get("seasons_r07", {}).items()) + f" -- **{'PASS' if v.get('v2_pass') else 'FAIL'}**", "",
          f"V3 (ECB EUR/USD reference rate {ECB_LOCAL_TIME} {ECB_TZ} vs the EURUSD H1 bar, high-low range, tolerance {ECB_TOL}; need >= {ECB_MIN_HIT:.0%} and both +/-1 h shifts >= {ECB_SHIFT_MIN_GAP:.0%} lower): **{'PASS' if v.get('v3_pass') else 'FAIL'}**", "",
          "| rule | shift (h) | ECB days | bars found | hit rate high-low | hit rate open-close |", "|---|---|---|---|---|---|"]
    for k, h in v.get("hits", {}).items():
        rule, s = k.split("|")
        L.append(f"| {rule} | {s} | {h['days']} | {h['bars_found']} | {h['hit_highlow']:.4f} | {h['hit_open_close']:.4f} |")
    L += ["", "Days when the US and EU summer rules differ, up to 2022-06-30 (where the Study 22 rule and the always-EU rule disagree), shift 0:", "", "| rule | days | hit rate high-low |", "|---|---|---|"]
    L += [f"| {k} | {h['bars_found']} | {h['hit_highlow']:.4f} |" for k, h in v.get("gap_days_pre_2022", {}).items()]
    L.append("")
    if not r["invalid"]:
        for t, nm in (("A", "Test A -- Asian-range sweep, fade"), ("B", "Test B -- CRT on D1, reversal")):
            x = r["tests"][t]
            L += [f"## {nm}", "", f"Trades {x['n_trades']} (evaluable: {x['evaluable']}).  P&L in range units (Test A: the Asian range; Test B: yesterday's D1 range), net of the Study 17 spread, the $4.00/lot commission"
                  + (" and financing." if t == "B" else "; intraday, so no swap."), ""]
            if "stats" not in x:
                L += ["No trades.", ""]
                continue
            g = x["gates"]
            s, c = x["stats"], x["continuation"]
            L += ["| gate | value | pass |", "|---|---|---|",
                  f"| G1 mean net per trade, t | {_f(g['G1']['mean'], 4)}, t {_f(g['G1']['t'], 2)} (need > 0, t >= {GATE_G1_MIN_T}) | {g['G1']['pass']} |",
                  f"| G2 net Sharpe | {_f(g['G2']['net_sharpe'], 3)} (need > {GATE_G2_NET_SHARPE}) | {g['G2']['pass']} |",
                  f"| G3 positive sub-periods | {g['G3']['n_positive']} of {N_SUBPERIODS}: " + ", ".join(f"{q['label']} {_f(q['net_total'], 1)}" for q in g["G3"]["subperiods"]) + f" | {g['G3']['pass']} |",
                  f"| G4 net Sharpe {RECENT_START[:4]}-2026 | {_f(g['G4']['net_sharpe_recent'], 3)} (need > 0) | {g['G4']['pass']} |",
                  f"| G5 vs random-direction null | Sharpe {_f(g['G5']['net_sharpe'], 3)} vs p{GATE_G5_PERCENTILE} {_f(g['G5']['null_p95'], 3)} (null median {_f(g['G5']['null_median'], 3)}; strategy at the {g['G5']['pctile']:.1f}th percentile) | {g['G5']['pass']} |", "",
                  *(["G5 note: the strategy's net Sharpe is not positive, so passing G5 only means it loses less per unit of daily volatility than the random-direction null (a likely reason, not tested here: random directions diversify across instruments and lower the daily volatility).  G5 cannot rescue a test that fails G1 or G4.", ""]
                    if g["G5"]["pass"] and g["G2"]["net_sharpe"] <= 0 else []),
                  f"Gross Sharpe {_f(x['gross_sharpe'], 3)}; mean gross {_f(x['mean_gross'], 4)} and mean cost {_f(x['mean_cost'], 4)} range units per trade"
                  + (f"; mean financing {_f(x['mean_fin'], 4)}" if t == "B" else "") + ".", "",
                  "### Report-only: win rate versus win/loss size", "",
                  "| | win rate | avg win | avg loss | payoff (avg win / avg loss) | break-even win rate | mean net |", "|---|---|---|---|---|---|---|",
                  f"| fade / reversal | {s['win_rate']:.1%} | {_f(s['avg_win'], 3)} | {_f(s['avg_loss'], 3)} | {_f(s['payoff'], 2, False)} | {_f(s['breakeven_win_rate'] * 100, 1, False)}% | {_f(s['mean'], 4)} |",
                  f"| breakout / continuation (same triggers, mirrored geometry) | {c['win_rate']:.1%} | {_f(c['avg_win'], 3)} | {_f(c['avg_loss'], 3)} | {_f(c['payoff'], 2, False)} | {_f(c['breakeven_win_rate'] * 100, 1, False)}% | {_f(c['mean'], 4)} |", "",
                  f"Win rate alone does not say whether a strategy pays: it must be read with the payoff ratio against the break-even win rate.  Day-clustered t of the fade: {_f(s['t_day_clustered'], 2)}.  "
                  f"Continuation direction: t {_f(c['t'], 2)}, net Sharpe {_f(c['net_sharpe'], 3)}, mean gross {_f(c['mean_gross'], 4)} range units against {_f(x['mean_gross'], 4)} for the fade (report-only; not a gate, not registered).", "",
                  "Exit reasons: " + ", ".join(f"{k} {n}" for k, n in x["exit_reasons"].items()) + ".", "",
                  "### Report-only: per instrument", "", "| instrument | trades | mean net | t | win rate | mean gross | mean cost | total net |", "|---|---|---|---|---|---|---|---|"]
            L += [f"| {k} | {p['n']} | {_f(p['mean'], 4)} | {_f(p['t'], 2)} | {p['win_rate']:.1%} | {_f(p['mean_gross'], 4)} | {_f(p['mean_cost'], 4)} | {_f(p['net_total'], 1)} |"
                  for k, p in x["per_instrument"].items()]
            L.append("")
    L += ["## Skipped days / signals (reasons)", ""]
    for t in ("A", "B"):
        tot = Counter()
        for d in r["skips"][t].values():
            tot.update(d)
        L.append(f"- Test {t}: " + (", ".join(f"{k} {n}" for k, n in sorted(tot.items())) or "none"))
    L += ["", "## Assumptions and caveats", "",
          f"- **Commission** ${COMMISSION_USD_PER_LOT_RT:.2f} per lot round trip, measured in Study 23 on three pairs (EURUSD, USDJPY, USDCAD), is APPLIED TO ALL SEVEN instruments including XAUUSD (100 oz lot) as an assumption.",
          "- **Spreads** are the Study 17 / Study 13a median round-trip costs.  Study 13a was run on a prop-firm evaluation account whose execution was likely simulated (see its correction notice); the bars are MetaQuotes-Demo.  Neither is a retail broker's live pricing, and XAUUSD's cost (519 points) is large relative to the other instruments.",
          f"- Stops sit {STOP_BUFFER_RT_COSTS:g} round-trip cost beyond the sweep extreme; fills use bar prices (the bid) with a flat round-trip cost, not bid/ask per bar.  Same-bar stop and target: stop first (pessimistic).",
          f"- Test B financing: Study 17 / 14 convention, pro rata by calendar days; the policy-rate carry is missing (taken as 0) for {r['carry_missing_share_B']:.1%} of Test B trades (e.g. the NZD series ends in 2024-12).",
          "- Trades are sized so the day's range is one unit, so a pooled mean is in range units; instruments with wide ranges (gold) are not up-weighted.  Trades of different instruments on the same day are correlated, so the trade-level t overstates precision; the day-clustered t is reported above.",
          "- Ten gates are registered (G1-G5 x two tests).  Report-only items (continuation direction, per instrument, day-clustered t) are not gates and not registered.", "",
          "## Amendments", ""] + ([f"- {a}: {b}" for a, b in AMENDMENTS] or ["- none"])
    if r.get("bug30_note"):
        L[2:2] = [f"**{r['bug30_note']}**", ""]
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 27 (Asian-range sweep at the London open, CRT on D1): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    if r["invalid"]:
        return f"Study 27 (Asian-range sweep at the London open, CRT on D1, `{OUT_DIR}/FINDINGS.md`): INVALID (clock validation failed)"
    cells = []
    for t, nm in (("A", "Test A"), ("B", "Test B")):
        x = r["tests"][t]
        g = x["gates"]
        cells.append(f"{nm} {x['verdict']} ({x['n_trades']} trades; " + ", ".join(f"{k} {'PASS' if g[k]['pass'] else 'FAIL'}" for k in GATES) + ")")
    return f"Study 27 (Asian-range sweep at the London open, CRT on D1, `{OUT_DIR}/FINDINGS.md`): " + "; ".join(cells)


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items() if k != "_trades"}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def main() -> None:
    os.chdir(REPO)
    os.environ.setdefault("AI_FOREX_DATA_DIR", data_dir())
    sys.path.insert(0, SRC)
    import study17_candlestick as s17
    carry_sig, mk, _ = s17.load_financing()
    h1s = {t: load_bars(t, "H1") for t in INSTRUMENTS}
    d1s = {t: load_bars(t, "D1") for t in INSTRUMENTS}
    res = run_all(h1s, d1s, carry_sig, mk, s17, load_ecb())
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    json.dump(_clean(res), open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1, default=str)
    pd.concat(res["_trades"].values(), ignore_index=True).to_csv(os.path.join(out, "trades.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(_clean(res)))
    print(readme_status(REPO))


if __name__ == "__main__":
    main()
