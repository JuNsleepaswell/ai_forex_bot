#!/usr/bin/env python3
"""
study37_month_end_fix.py -- Study 37: month-end hedging flows into the London 4pm fix.  Does the relative month-to-date equity return (US minus foreign, local currency) predict the move of the
foreign currency against the USD between 15:00 and 16:00 London on the last trading day of the month?

HYPOTHESIS (pre-registered; Melvin & Prins 2015): international equity managers hedge once a month at the WM/Reuters 4pm London fix on the last business day, sizing the hedge from equity returns up to the
close of the day before.  When US equities outperform foreign equities over the month, hedged foreign investors SELL USD into the fix, so the foreign currency rises against the USD in the hour before it.

SOURCES (cited as the design basis): Melvin, M. and Prins, J. (2015), 'Equity hedging and exchange rates at the London 4:00 p.m. fix', Journal of Financial Markets 22, 50-72 (workshop version: ECB Third FX
Workshop, Nov 2013; sample 2004-04-28 to 2012-12-31, G10, panel slope -0.0142 for the 15:00-16:00 London return on the relative month-to-date equity return, R2 0.03).  WM/Reuters fix window: the WM
presentation to the ECB FX contact group (12 Nov 2015) states '15th February 2015 - extended the fixing calculation window from 1 minute to 5 minutes for all currencies' (2.5 minutes before to 2.5 minutes
after the hour); recommended by the FSB, 'Foreign Exchange Benchmarks, Final Report', 30 Sept 2014.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  What was looked at before this commit: file names and first/last timestamps of the H1/D1 files, Study 27's code (clock and cost rules), the
Tiingo ETF files (dates and the existence of every needed date; no ETF return was computed) and the published papers above.  NO FX price, return or trade outcome was read.  The implementation is added in a
LATER commit; tests/test_study37_month_end_fix.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-20; committed BEFORE any FX price was read)
# =============================================================================================
STUDY = "Study 37"
HYPOTHESIS = "relative month-to-date equity return (US minus foreign, local currency) predicts the foreign currency's move against the USD from 15:00 to 16:00 London on the last trading day of the month (hedging at the WM fix)"

# DATA AND CLOCK.  FX bars: data/study17_demo/{PAIR}_H1.csv and _D1.csv (MetaQuotes-Demo; the final row of each file, the bar still forming at the pull, is dropped).  H1 starts 2018-01-02, D1 2010-01-04.
# Equities: Tiingo adjusted close (adjClose, total-return adjusted), raw files data/stocks/raw/{TICKER}.json (git-ignored).  Clock: server = UTC+3 from the last Sunday of March to the day before the last
# Sunday of October, else UTC+2, in EVERY year (Study 27 CLOCK_RULE always_eu, validated there for this dataset); London time (Europe/London) is therefore ALWAYS server time minus 2 hours.  An H1 bar's
# timestamp is its OPEN time.  NZDUSD is dropped (no clean proxy; Chaban, cited in the paper, finds the link weak for commodity currencies).
FX_DIR_REL = "data/study17_demo"
CLOCK_RULE = "always_eu"
LONDON_MINUS_SERVER_H = -2
PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD")
PAIR_SIGN = {"EURUSD": +1, "GBPUSD": +1, "AUDUSD": +1, "USDJPY": -1, "USDCAD": -1}      # s: +1 = the pair rises when the FOREIGN currency strengthens; -1 = the pair falls
US_PROXY = "SPY"
FOREIGN_PROXY = {"EURUSD": "EZU", "GBPUSD": "EWU", "USDJPY": "EWJ", "AUDUSD": "EWA", "USDCAD": "EWC"}
EUR_PROXY_REPORT_ONLY = "VGK"
COMMON_FOREIGN_REPORT_ONLY = "EFA"

# SAMPLE.  Events are the months 2018-01 .. 2026-11 (SAMPLE_START_MONTH is final; the original-machine data are NOT used).  Event day t = the last day of the month on which SPY has a close.
# EXPECTED_MONTHS = 107 (verified from the SPY dates on 2026-12-20: first event day 2018-01-31, last 2026-11-30; all eight ETFs have a close on every needed date).  A (pair, month) is DROPPED, counted and
# reported, if the pair's H1 file lacks the 15:00 or the 16:00 London bar on t, or if a D1 close needed for the signal is unavailable.
SAMPLE_START_MONTH = "2018-01"
SAMPLE_END_MONTH = "2026-11"
EXPECTED_MONTHS = 107
WINDOW_START_H = 15                        # London wall clock, on day t
WINDOW_END_H = 16

# SIGNAL (known before 15:00 on t).  For ticker k: r_k = adjClose(t-1) / adjClose(p) - 1, p = the last SPY date of the PREVIOUS month, t-1 = the SPY date before t.
#   r_FX (the foreign currency's return against the USD, same two dates) from the pair's D1 Close on server date d (latest D1 bar with date <= d; a gap of more than 3 days drops the pair-month):
#       EURUSD, GBPUSD, AUDUSD: C(t-1)/C(p) - 1;  USDJPY, USDCAD: C(p)/C(t-1) - 1.
#   LOCAL-currency foreign return: r_loc = (1 + r_foreign_ETF) / (1 + r_FX) - 1.   x = 100 x (r_loc - r_SPY)  in percentage points (the paper's sign: foreign minus US).
#   The D1 bar dated d closes at server 24:00 of d = 22:00 London, i.e. 0-2 hours after the US close and long before 15:00 on t: no look-ahead.
# TRADE.  Foreign currency vs USD, entry at the OPEN of the H1 bar starting 15:00 London on t, exit at the OPEN of the bar starting 16:00 London on t.
#   x < 0 (US outperformed): LONG the foreign currency vs USD (L = +1; buy EURUSD, GBPUSD, AUDUSD, sell USDJPY, USDCAD).  x > 0: the opposite (L = -1).  x == 0: no trade.
#   Pair direction d = L x PAIR_SIGN.  gross price move = d x (O16 - O15).  NET = gross - round-trip spread - commission, both in price units; spread = the Bug #30 CORRECTED Study 13a/17 round-trip spread
#   (bug30_recompute 'fixed' -> study27 RT_COST_POINTS), commission = the Fusion $4/lot round trip through the contract size (Study 27 cost_price); NO financing (the window does not cross a rollover).
#   NET RETURN = 10,000 x net / O15 in BASIS POINTS OF NOTIONAL, pooled over the pair-trades.  CORRECT = gross > 0 (a zero gross move is excluded from accuracy).
#   PLACEBO = always-long-USD: the opposite of L = +1 (SHORT the foreign currency) every month, same pairs, dates, prices and costs.
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 37
NULL_SHUFFLES = 1000
NULL_SEED = 37
BLOCK = "month (all pairs of one month-end are one cluster)"
MIN_MONTHS = 80                            # months with at least one valid pair-trade; fewer -> NOT EVALUABLE
MIN_OBS = 400                              # valid (pair, month) observations; fewer -> NOT EVALUABLE
MIN_HALF_MONTHS = 40                       # G5 only: a half with fewer months -> G5 NOT EVALUABLE (FAIL)

# PRIMARY TEST (P).  Pooled regression of y = 10,000 x s x ln(O16 / O15) (bp; + = the foreign currency strengthens vs USD) on x (percentage points) with PAIR fixed effects:  y = a_pair + b x + e.
#   H1: b < 0 (Melvin & Prins).  ONE-SIDED p = month-clustered (all pairs of a month together) bootstrap, BOOT_DRAWS draws, seed BOOT_SEED, RECENTRED: p = mean(b* - b_hat <= b_hat).  PASS: p < ALPHA.
#   The paper's coefficient -0.0142 corresponds to -1.42 bp per percentage point (reported for comparison, not a threshold).
# TRADING GATES on the sign rule above (G1 is REPORT-ONLY by decision):
#  G2: mean net return (bp) of the strategy minus that of the always-long-USD PLACEBO > 0, ONE-SIDED paired month bootstrap recentred p < ALPHA (the paired unit is the month: the mean over its pairs of
#      strategy net bp minus placebo net bp).
#  G3: mean NET return per pair-trade in basis points of notional > 0 (point estimate).
#  G4: mean net return (bp) > the 95th percentile of the null of mean net return, the null being NULL_SHUFFLES permutations of the month-level SIGN VECTORS (the five signs of a month stay together) across
#      all valid months, costs and moves unchanged; a (pair, month) whose permuted sign is unavailable is skipped.  (The accuracy null is reported, not gated.)
#  G5: mean net return (bp) > 0 in BOTH halves (the earlier ceil(n/2) valid months, then the rest), point estimates, each half with at least MIN_HALF_MONTHS months.
# VERDICT: CONFIRMED = P and G2, G3, G4, G5 all pass.  NOT CONFIRMED = P passes and any of G2-G5 fails.  KILLED = P fails, or the study is NOT EVALUABLE.  The report lists every gate's result.
GATES = ("P", "G2", "G3", "G4", "G5")
GATES_COUNTED_IN_TALLY = 5
# MDE (report-only): the slope MDE at 80% power, one-sided ALPHA = (z_{1-ALPHA} + z_{0.8}) x the bootstrap SE of the slope; the net-return MDEs (G2, G3) likewise from the bootstrap SE of the mean (G2: of the
# paired difference).  Pre-run bracket from the paper alone: slope MDE 0.97-2.17 bp per pp against the published 1.42.
# REPORT-ONLY (no verdict): G1 accuracy > 0.5 with the month-clustered recentred bootstrap p and its MDE and permutation null; the same primary test and trading statistics with (a) VGK as the EUR proxy,
# (b) the RAW USD-denominated ETF returns (no currency conversion), (c) the common signal SPY vs EFA (USD returns) applied to all five pairs in the same direction; per pair and per half; the month-clustered
# CR1 t of the slope; the slope against the paper's -1.42 bp per pp; a CONTROL-DAY regression (the same weekday one week before t, signal built the same way from that day's t-1, skipped if it is not an SPY
# and bar day).
# KNOWN LIMITS (noted, not gated): VGK holds UK and Swiss stocks and EZU only euro-area ones (the reason for the EZU choice); the D1 close is 0-2 hours after the US close; the Study 13a spread is a session
# median, not the fix-time spread; H1 prices are bids; the WM/Reuters window was 1 minute (+-30 s EBS, +-1 min Reuters) in the paper's sample and is 5 minutes (15:57:30-16:02:30) from 15 Feb 2015, so the whole
# sample here is under the 5-minute rule and the bar open at 16:00 is its centre.  The joint CONFIRMED verdict has low power by construction.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study37_month_end_fix.py)
# =============================================================================================
AMENDMENTS = []   # dated post-result decisions go here, outside the constants block
NOTES = [   # dated post-result notes (nothing in the frozen rules changed)
    ("2026-12-20", "Per-half slopes were not produced by the single run (its breakdown computes slopes per pair only); they were computed afterwards from results/study37/trades.csv with the same slope function (src/study37_halfslopes.py) and written to results/study37/per_half_slopes.json. Report-only: no gate or verdict depends on them."),
    ("2026-12-20", "Per-pair hits (AUDUSD, GBPUSD) and the post-hoc second-half slope are not evidence; no follow-up derived from them."),
]

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

DROP_REASONS = ("no_window_bar", "no_d1_close", "zero_signal")


# ----------------------------------------------------------------------------------------------------------------- clock
def london_naive(idx) -> pd.DatetimeIndex:
    """Server wall clock -> London wall clock: always server minus 2 hours (Study 27 'always_eu': server UTC+3 in EU summer, UTC+2 otherwise; London UTC+1 / UTC+0)."""
    return pd.DatetimeIndex(idx) + pd.Timedelta(hours=LONDON_MINUS_SERVER_H)


def window_opens(open_series: pd.Series, hour_a: int = WINDOW_START_H, hour_b: int = WINDOW_END_H) -> dict:
    """{London date: (open of the bar starting hour_a:00 London, open of the bar starting hour_b:00 London)} for the days that have BOTH bars.  `open_series` is indexed by SERVER bar-open time."""
    s = pd.Series(np.asarray(open_series, dtype=float), index=london_naive(open_series.index))
    s = s[~s.index.duplicated()]
    a = s[(s.index.hour == hour_a) & (s.index.minute == 0)]
    b = s[(s.index.hour == hour_b) & (s.index.minute == 0)]
    a.index, b.index = a.index.normalize(), b.index.normalize()
    return {d: (float(a[d]), float(b[d])) for d in a.index.intersection(b.index)}


# ----------------------------------------------------------------------------------------------------------------- events
def event_days(spy_index, start: str = SAMPLE_START_MONTH, end: str = SAMPLE_END_MONTH) -> list:
    """One event per month: t = the last SPY date of the month, tm1 = the SPY date before t, p = the last SPY date of the PREVIOUS month."""
    idx = pd.DatetimeIndex(spy_index).sort_values()
    per = idx.to_period("M")
    out = []
    for mth in pd.period_range(start, end, freq="M"):
        days, prev = idx[per == mth], idx[per == mth - 1]
        if len(days) == 0 or len(prev) == 0:
            continue
        t = days[-1]
        out.append({"month": str(mth), "t": t, "tm1": idx[idx.get_loc(t) - 1], "p": prev[-1]})
    return out


def control_events(events: list, spy_index) -> list:
    """Report-only control days: the same weekday one week before t (t - 7 calendar days), kept only if it is an SPY day; its signal runs from the same p to ITS previous SPY day."""
    idx = pd.DatetimeIndex(spy_index).sort_values()
    out = []
    for e in events:
        tc = e["t"] - pd.Timedelta(days=7)
        if tc in idx and tc > e["p"]:
            i = idx.get_loc(tc)
            if idx[i - 1] > e["p"] or idx[i - 1] == e["p"]:
                out.append({"month": e["month"], "t": tc, "tm1": idx[i - 1], "p": e["p"]})
    return out


# ----------------------------------------------------------------------------------------------------------------- signal
def etf_return(series: pd.Series, p, tm1) -> float:
    return float(series[tm1] / series[p] - 1.0)


def fx_close_on(close: pd.Series, d, max_gap_days: int = 3):
    """D1 close of the latest bar dated <= d (server date); None if there is none or it is more than max_gap_days older."""
    sel = close[close.index <= pd.Timestamp(d)]
    if len(sel) == 0 or (pd.Timestamp(d) - sel.index[-1]).days > max_gap_days:
        return None
    return float(sel.iloc[-1])


def fx_return(pair: str, close: pd.Series, p, tm1):
    """Return of the FOREIGN currency against the USD between D1 closes at p and tm1: EURUSD/GBPUSD/AUDUSD C1/C0-1; USDJPY/USDCAD C0/C1-1.  None if a close is unavailable."""
    c0, c1 = fx_close_on(close, p), fx_close_on(close, tm1)
    if c0 is None or c1 is None:
        return None
    return c1 / c0 - 1.0 if PAIR_SIGN[pair] > 0 else c0 / c1 - 1.0


def local_return(r_usd_etf: float, r_fx: float) -> float:
    """Foreign equity return in LOCAL currency from the USD-denominated ETF return and the foreign currency's return against the USD: (1 + r_usd) / (1 + r_fx) - 1."""
    return (1.0 + r_usd_etf) / (1.0 + r_fx) - 1.0


def signal_x(r_foreign: float, r_us: float) -> float:
    """Percentage points, the paper's sign: foreign minus US."""
    return 100.0 * (r_foreign - r_us)


# ----------------------------------------------------------------------------------------------------------------- trade
def trade(pair: str, x: float, o15: float, o16: float, spread: float, commission: float):
    """One (pair, month) observation.  L = +1 (long the FOREIGN currency vs USD) if x < 0, -1 if x > 0, None if x == 0.  d = L x PAIR_SIGN.  gross = d (o16 - o15); net = gross - spread - commission;
    net_bp = 1e4 net / o15.  net_alt_bp = the opposite direction; placebo_bp = always-long-USD (short the foreign currency).  y_bp = 1e4 s ln(o16/o15) (+ = the foreign currency strengthens)."""
    if x == 0:
        return None
    s = PAIR_SIGN[pair]
    L = 1 if x < 0 else -1
    move = o16 - o15
    gross = L * s * move
    cost = spread + commission
    return {"pair": pair, "x": float(x), "L": L, "direction": L * s, "gross": gross, "net": gross - cost, "net_bp": 1e4 * (gross - cost) / o15, "net_alt_bp": 1e4 * (-gross - cost) / o15,
            "placebo_bp": 1e4 * (-s * move - cost) / o15, "spread": spread, "commission": commission, "y_bp": 1e4 * s * float(np.log(o16 / o15)),
            "correct": None if gross == 0 else bool(gross > 0)}


def build_observations(events, eq, d1close, fx_opens, cost_fn, mode: str = "local", proxy: dict = None):
    """Observations (pair, month).  eq {ticker: adjClose Series}, d1close {pair: D1 close Series (server date)}, fx_opens {pair: window_opens dict}, cost_fn(pair, entry) -> (total, spread, commission).
    mode 'local' = the primary signal (ETF return converted to local currency); 'raw' = USD ETF return as it is; 'common' = FOREIGN = EFA for every pair (USD returns, report-only).
    Returns (observations, dropped counts)."""
    proxy = dict(FOREIGN_PROXY if proxy is None else proxy)
    obs, dropped = [], {k: 0 for k in DROP_REASONS}
    for ev in events:
        for pair in PAIRS:
            win = fx_opens[pair].get(pd.Timestamp(ev["t"]))
            if win is None:
                dropped["no_window_bar"] += 1
                continue
            tick = COMMON_FOREIGN_REPORT_ONLY if mode == "common" else proxy[pair]
            r_for = etf_return(eq[tick], ev["p"], ev["tm1"])
            if mode == "local":
                rfx = fx_return(pair, d1close[pair], ev["p"], ev["tm1"])
                if rfx is None:
                    dropped["no_d1_close"] += 1
                    continue
                r_for = local_return(r_for, rfx)
            x = signal_x(r_for, etf_return(eq[US_PROXY], ev["p"], ev["tm1"]))
            _, spread, comm = cost_fn(pair, win[0])
            t = trade(pair, x, win[0], win[1], spread, comm)
            if t is None:
                dropped["zero_signal"] += 1
                continue
            t.update({"month": ev["month"], "date": str(pd.Timestamp(ev["t"]).date())})
            obs.append(t)
    return obs, dropped
