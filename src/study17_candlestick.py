#!/usr/bin/env python3
"""
study17_candlestick.py -- Study 17: classic H1 candlestick patterns + D1 trend filter.  ONE-DAY SCREEN.

Hypothesis, stated before any result: the retail "multi-timeframe" method -- take a textbook H1
candlestick pattern only in the direction of the higher-timeframe (D1) trend -- has a directional
edge before costs.  Pre-committed: exactly three patterns, one trend filter, one entry rule, one exit
rule, no stops/targets (a single design, not a search).  Nothing here is tuned after results.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the closing rule ONLY.  No signal has
been computed.  The implementation is added in a LATER commit; git history is the evidence that
the gates preceded the results, and tests/test_study17_candlestick.py fails if the constants block
changes after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS
outside the constants block.  If S1 or S4 fails the idea is KILLED; if all four pass nothing further
is built until the owner decides on a full study.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-15; committed BEFORE any result is computed)
# =============================================================================================

# ---- instruments and data ---------------------------------------------------------------------
# The existing H1 FX universe, repo data files {ticker}_H1.csv and {ticker}_D1.csv (columns
# time, Open, High, Low, Close, Volume; broker server time).  H4 is NOT used (the trend filter is D1).
INSTRUMENTS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD", "XAUUSD")
N_INSTRUMENTS = 7
H1_FILE = "{ticker}_H1.csv"
D1_FILE = "{ticker}_D1.csv"
BAR_SECONDS = 3600                # an H1 bar; "consecutive" bars are exactly this far apart

# ---- patterns (H1; EXACTLY these three; textbook rules, evaluated on COMPLETED bars) ----------
# Notation: bar t is the pattern-completing bar; O, H, L, C are its open/high/low/close; "prev" is
# bar t-1 and "mother" bar t-2.  range = H - L; bars with range <= 0 never form a pattern.
# All bars used by a pattern must be CONSECUTIVE H1 bars (timestamps exactly BAR_SECONDS apart);
# a pattern that spans a weekend or any data gap is not a pattern and is skipped.
#
#   bull_engulfing : prev is bearish (C_prev < O_prev) and bar t is bullish (C > O) and the body of
#                    bar t engulfs the body of prev:  O <= C_prev  and  C >= O_prev.   Direction LONG.
#   bear_engulfing : prev bullish, bar t bearish, O >= C_prev and C <= O_prev.        Direction SHORT.
#   pin_bar        : one wick is at least PIN_WICK_FRAC of the bar range, the pin points away from
#                    the trade.  Bullish pin (LONG):  (min(O,C) - L) >= PIN_WICK_FRAC * range.
#                    Bearish pin (SHORT):             (H - max(O,C)) >= PIN_WICK_FRAC * range.
#                    (Both wicks cannot reach 2/3 of the range at once.)
#   inside_bar     : bar t-1 is an inside bar of mother t-2 (H_prev < H_mother and L_prev > L_mother,
#                    strict), and bar t CLOSES beyond the mother range: C > H_mother -> LONG,
#                    C < L_mother -> SHORT.
# The pattern is complete only at the CLOSE of bar t; a pattern bar never uses bar t+1.
PATTERNS = ("engulfing", "pin_bar", "inside_bar")      # engulfing = bull_engulfing + bear_engulfing
N_PATTERNS = 3
PIN_WICK_FRAC = 2.0 / 3.0

# ---- trend filter (D1; no lookahead) ----------------------------------------------------------
# Trade only in the direction of the D1 trend: LONG only if the last COMPLETED D1 close is above its
# 50-period SMA, SHORT only if below (equal -> no trade).  A D1 bar dated d is completed at d + 24h,
# so at an entry timestamp T only D1 bars with date + 24h <= T are used (the D1 bar containing T is
# NEVER used).  The SMA is over the last D1_SMA_PERIOD completed D1 closes, including the latest.
D1_SMA_PERIOD = 50
D1_BAR_SECONDS = 86400

# ---- entry and exit ---------------------------------------------------------------------------
# ENTRY at the OPEN of the first H1 bar after the pattern-completing bar t (bar t+1; its timestamp
# must be exactly BAR_SECONDS after bar t, else no trade).  EXIT after HOLD_BARS H1 bars, at the
# CLOSE of bar t+HOLD_BARS (bars t+1 .. t+HOLD_BARS must all be consecutive, else no trade).
# No stop, no target, no re-entry rule.  Signals are independent trades; signals that overlap in time
# on the same instrument STACK (their signed sizes add; costs are charged per trade, no netting).
HOLD_BARS = 4
# Trade return (price) = direction * (exit_close / entry_open - 1).

# ---- sizing -----------------------------------------------------------------------------------
# Equal-risk, same convention as Study 15: each trade's size (fraction of NAV) =
# min(RISK_PER_POSITION / vol, MAX_POSITION), vol = annualised stdev of the last VOL_WINDOW COMPLETED
# D1 daily returns (D1 bars completed at the entry timestamp, same completion rule as the trend filter).
VOL_WINDOW = 21
RISK_TOTAL = 0.10
RISK_PER_POSITION = RISK_TOTAL / N_INSTRUMENTS
MAX_POSITION = 3.0
ANN_DAYS = 252
# Trade P&L is assigned to the calendar date of the EXIT bar's completion; the daily series covers
# every calendar weekday in the common sample (days without a trade carry 0).  Fleet P&L = sum over
# all trades of all instruments and patterns.  Sharpe = mean / std * sqrt(ANN_DAYS) of that series.

# ---- costs and financing (Study 13a measured costs; financing as in Study 14) ------------------
# Round-trip cost per instrument = Study 13a MEDIAN round-trip cost, broker points
# (results/broker_costs/FINDINGS.md, "Cost-to-ATR Ratios" table, column "RT pts").  Charged in full
# on every trade (entry + exit together); no netting.  1 broker point is POINT_SIZE price units.
RT_COST_POINTS = {"EURUSD": 6.00, "GBPUSD": 6.87, "USDJPY": 9.29, "AUDUSD": 6.72,
                  "USDCAD": 10.66, "NZDUSD": 6.85, "XAUUSD": 519.28}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3, "AUDUSD": 1e-5,
              "USDCAD": 1e-5, "NZDUSD": 1e-5, "XAUUSD": 1e-2}
# A "pip" for the report-only gross-pips-per-trade line = PIP_POINTS broker points.
PIP_POINTS = 10
# Trade cost (fraction of NAV) = size * RT_COST_POINTS * POINT_SIZE / entry_open.
# Financing: pro-rata by time held (HOLD_BARS hours / (24*365)) at (a) the Study 14 lagged policy-rate
# differential for the pair's direction (long base / short quote earns base-rate minus quote-rate;
# USD-base pairs carry the opposite sign of the X/USD convention) and (b) the Study 14 broker mark-up
# (median G10 swap spread from results/broker_costs), charged per unit |position|.  XAUUSD has no
# policy-rate differential in Study 14: its carry term is 0 and it pays the same G10 median mark-up.
FINANCING_YEAR_HOURS = 24 * 365

# ---- SCREEN GATES (generous on purpose; cheap kill test) --------------------------------------
# All gates are evaluated on the FLEET: the three patterns pooled, trend filter ON, all instruments.
GATE_S1_GROSS_SHARPE = 0.3        # fleet gross Sharpe, full sample
GATE_S2_NET_SHARPE = 0.2          # fleet net Sharpe after costs and financing
GATE_S3_MIN_POSITIVE_SUBPERIODS = 2   # gross Sharpe > 0 in >= 2 of N_SUBPERIODS
N_SUBPERIODS = 3                  # equal thirds by calendar month
GATE_S4_PERCENTILE = 95           # strategy gross Sharpe must beat this percentile of the null
PERM_RUNS = 500
PERM_SEED = 17
# S4 null: per instrument keep the SAME number of long trades and the SAME number of short trades as
# the strategy (same trade count and direction mix), same HOLD_BARS hold and same sizing rule; choose
# the entry bars UNIFORMLY AT RANDOM among that instrument's eligible H1 bars (a bar is eligible if
# the entry bar and the following HOLD_BARS-1 bars are consecutive and size is defined); the null does
# NOT condition on the D1 trend.  Fleet gross Sharpe of each run; 500 runs.
GATES = ("S1", "S2", "S3", "S4")
GATES_THAT_KILL = ("S1", "S4")    # CLOSING RULE: if S1 or S4 fails the idea is KILLED; record and stop
NEAR_MISS_FRAC = 0.10

# ---- multiple-testing tally -------------------------------------------------------------------
# Three patterns were tested, so ALL THREE are counted: S1-S4 x N_PATTERNS gates are registered in
# results/gate_registry.csv, counted even if the idea is killed.  (The gates themselves are evaluated
# once, on the pooled three-pattern fleet; the per-pattern numbers are report-only.)
GATES_COUNTED_IN_TALLY = len(GATES) * N_PATTERNS

# Report-only (never gates): per-pattern and per-instrument results; the SAME three patterns WITHOUT
# the D1 trend filter; average gross pips per trade vs the measured round-trip cost per trade (in pips).

# =============================================================================================

# IMPLEMENTATION (added after the constants were committed in 3693813)
import json

import numpy as np
import pandas as pd

from study15_cot import marginal_str, month_thirds, sharpe_d   # shared Study 15 helpers (unchanged)

SQRT_D = np.sqrt(ANN_DAYS)
OUT_DIR = os.path.join("results", "study17")
DATA_DIR = os.environ.get("AI_FOREX_DATA_DIR", os.path.join(REPO, "data", "study17_demo"))
# Dated, after-the-constants decisions go here ONLY (outside the constants block).  Both were made
# 2026-12-15 while writing the implementation, BEFORE any result was computed.
AMENDMENTS = [
    ("2026-12-15", "Day assignment: a trade whose exit bar completes at 00:00 on a Saturday (the Friday 23:00 bar) "
                   "or Sunday is assigned to the preceding Friday, because the daily series covers weekdays only. "
                   "Applies to the exit-date rule in the constants block; no result existed."),
    ("2026-12-15", "S4 null eligibility additionally requires the D1 SMA to be defined at the entry bar, so the null "
                   "and the strategy cover the same calendar span (it does NOT condition on trend direction). "
                   "No result existed."),
    ("2026-12-15", "Data source: MetaQuotes-Demo server on a second device, not the Study 13a broker. "
                   "Prices, history depth and server UTC offset may differ. Costs remain the Study 13a measured values. "
                   "All seven instruments were pulled from this server into data/study17_demo/ (git-ignored; no other study reads it)."),
    ("2026-12-15", "Data checks made before running (no result existed): server UTC+2 (winter), D1 bar dated d = the H1 bars of server date d "
                   "(open/high/low/close match 100% for all seven), so D1 completion = date + 24h holds. The final row of each pulled file is the bar still "
                   "forming at fetch time and is dropped by load_bars. The older part of the original-broker AUDUSD file (before 2025-03) is timestamped "
                   "1 hour later than this server in every season and is not used by this study."),
]
# Carry convention (Study 14 / 15: carry_sig = local rate - USD rate, X/USD quoting): a long X/USD earns
# +carry; USD-base pairs earn the opposite; gold has no policy-rate differential.
CARRY_CCY = {"EURUSD": "EUR", "GBPUSD": "GBP", "AUDUSD": "AUD", "NZDUSD": "NZD", "USDJPY": "JPY", "USDCAD": "CAD"}
CARRY_SIGN = {"EURUSD": 1.0, "GBPUSD": 1.0, "AUDUSD": 1.0, "NZDUSD": 1.0, "USDJPY": -1.0, "USDCAD": -1.0, "XAUUSD": 0.0}
PIP_SIZE = {k: PIP_POINTS * POINT_SIZE[k] for k in INSTRUMENTS}
_HOUR = np.timedelta64(BAR_SECONDS, "s")


# --------------------------------------------------------------------------- data ------------------
def load_bars(ticker: str, kind: str, data_dir: str | None = None) -> pd.DataFrame:
    tpl = H1_FILE if kind == "H1" else D1_FILE
    p = os.path.join(data_dir or DATA_DIR, tpl.format(ticker=ticker))
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    # The final row of a freshly pulled MT5 file is the bar still forming at fetch time (AMENDMENT 4): dropped.
    return df[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]


def consec_from(times: pd.DatetimeIndex, k: int) -> np.ndarray:
    """c[i] is True iff bars i..i+k-1 exist and are exactly BAR_SECONDS apart (k >= 1)."""
    n = len(times)
    g = np.zeros(n, bool)
    if n > 1:
        g[1:] = np.diff(times.values) == _HOUR
    cs = np.concatenate([[0], np.cumsum(g)])
    i = np.arange(n)
    j = i + k - 1
    ok = j < n
    c = np.zeros(n, bool)
    c[ok] = (cs[j[ok] + 1] - cs[i[ok] + 1]) == (k - 1)
    return c


# --------------------------------------------------------------------------- patterns --------------
def _shift(a: np.ndarray, k: int, fill=0.0) -> np.ndarray:
    """a shifted so out[t] = a[t-k] (k>0), padded with fill."""
    out = np.full_like(a, fill)
    out[k:] = a[:-k]
    return out


def pattern_signals(h1: pd.DataFrame) -> dict:
    """{pattern: int array (+1 long / -1 short / 0 none) at the pattern-completing bar t}.  Only the
    three PATTERNS exist.  Uses bars t-2..t only; bar t+1 is never read."""
    O, H, L, C = (h1[c].values for c in ("Open", "High", "Low", "Close"))
    n = len(h1)
    rng = H - L
    good = rng > 0
    c2 = consec_from(h1.index, 2)
    c3 = consec_from(h1.index, 3)
    Op, Cp, Hp, Lp = (_shift(x, 1, np.nan) for x in (O, C, H, L))
    Hm, Lm = _shift(H, 2, np.nan), _shift(L, 2, np.nan)
    pair_ok = good & _shift(good, 1, False) & _shift(c2, 1, False)           # bars t-1, t consecutive, both with range
    trip_ok = good & _shift(good, 1, False) & _shift(good, 2, False) & _shift(c3, 2, False)
    with np.errstate(invalid="ignore"):
        bull_eng = pair_ok & (Cp < Op) & (C > O) & (O <= Cp) & (C >= Op)
        bear_eng = pair_ok & (Cp > Op) & (C < O) & (O >= Cp) & (C <= Op)
        lower = np.minimum(O, C) - L
        upper = H - np.maximum(O, C)
        bull_pin = good & (lower >= PIN_WICK_FRAC * rng)
        bear_pin = good & (upper >= PIN_WICK_FRAC * rng)
        inside = trip_ok & (Hp < Hm) & (Lp > Lm)
        ib_long = inside & (C > Hm)
        ib_short = inside & (C < Lm)
    return {"engulfing": bull_eng.astype(int) - bear_eng.astype(int),
            "pin_bar": bull_pin.astype(int) - bear_pin.astype(int),
            "inside_bar": ib_long.astype(int) - ib_short.astype(int)}


# --------------------------------------------------------------------------- D1 filter and vol -----
def d1_features(d1: pd.DataFrame) -> pd.DataFrame:
    """Indexed by COMPLETION time (D1 bar date + 24h): trend (+1 above SMA / -1 below / 0 equal / NaN) and
    annualised vol of the last VOL_WINDOW daily returns -- all from that bar and earlier bars only."""
    c = d1["Close"]
    sma = c.rolling(D1_SMA_PERIOD, min_periods=D1_SMA_PERIOD).mean()
    trend = np.sign(c - sma).where(sma.notna())
    vol = c.pct_change().rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std() * SQRT_D
    f = pd.DataFrame({"trend": trend, "vol": vol})
    f.index = d1.index + pd.Timedelta(seconds=D1_BAR_SECONDS)
    return f


def asof_d1(f: pd.DataFrame, T: pd.DatetimeIndex) -> pd.DataFrame:
    """D1 features known at each timestamp T: the latest bar whose completion time <= T (never the bar containing T)."""
    pos = f.index.searchsorted(T, side="right") - 1
    out = f.iloc[np.clip(pos, 0, None)].reset_index(drop=True)
    out.loc[pos < 0, :] = np.nan
    return out


# --------------------------------------------------------------------------- trades ----------------
def build_trades(ticker: str, h1: pd.DataFrame, d1: pd.DataFrame) -> pd.DataFrame:
    """One row per (pattern signal) with entry at the open of bar t+1 and exit at the close of bar t+HOLD_BARS.
    Includes signals against the trend (column `filtered` marks the ones the trend filter keeps)."""
    sig = pattern_signals(h1)
    n = len(h1)
    times = h1.index
    ok_run = consec_from(times, HOLD_BARS + 1)                    # bars t .. t+HOLD_BARS consecutive
    O, C = h1["Open"].values, h1["Close"].values
    f = d1_features(d1)
    rows = []
    for pat, s in sig.items():
        t = np.flatnonzero((s != 0) & ok_run)
        t = t[t + HOLD_BARS < n]
        if len(t) == 0:
            continue
        T = times[t + 1]
        feat = asof_d1(f, T)
        rows.append(pd.DataFrame({
            "ticker": ticker, "pattern": pat, "direction": s[t].astype(float), "signal_time": times[t],
            "entry_time": T, "exit_ts": times[t + HOLD_BARS] + pd.Timedelta(seconds=BAR_SECONDS),
            "entry_open": O[t + 1], "exit_close": C[t + HOLD_BARS],
            "trend": feat["trend"].values, "vol": feat["vol"].values}))
    if not rows:
        return pd.DataFrame(columns=["ticker", "pattern", "direction", "signal_time", "entry_time", "exit_ts",
                                     "entry_open", "exit_close", "trend", "vol", "size", "filtered"])
    tr = pd.concat(rows, ignore_index=True)
    tr = tr[np.isfinite(tr["trend"]) & np.isfinite(tr["vol"]) & (tr["vol"] > 0)].reset_index(drop=True)
    tr["size"] = np.minimum(RISK_PER_POSITION / tr["vol"], MAX_POSITION)
    tr["filtered"] = (tr["trend"] * tr["direction"]) > 0
    return tr


def price_day(exit_ts: pd.Series) -> pd.Series:
    """Calendar date of the exit bar's completion; Saturday/Sunday roll back to Friday (AMENDMENT 1)."""
    d = pd.to_datetime(exit_ts).dt.normalize()
    return d - pd.to_timedelta(np.where(d.dt.weekday == 5, 1, np.where(d.dt.weekday == 6, 2, 0)), unit="D")


def price_trades(tr: pd.DataFrame, carry_sig: pd.DataFrame | None, markup_pa: float) -> pd.DataFrame:
    """Add gross / cost / financing / net (fractions of NAV) and gross pips per trade."""
    tr = tr.copy()
    if tr.empty:
        for c in ("gross", "cost", "fin", "net", "gross_pips", "cost_pips", "day"):
            tr[c] = []
        return tr
    tk = tr["ticker"]
    ret = tr["direction"] * (tr["exit_close"] / tr["entry_open"] - 1.0)
    tr["gross"] = tr["size"] * ret
    pt = tk.map(POINT_SIZE)
    tr["cost"] = tr["size"] * tk.map(RT_COST_POINTS) * pt / tr["entry_open"]
    if carry_sig is not None:
        me = (pd.DatetimeIndex(tr["entry_time"]).normalize() + pd.offsets.MonthEnd(0))
        carry = np.zeros(len(tr))
        for t, ccy in CARRY_CCY.items():
            m = (tk == t).values
            if m.any() and ccy in carry_sig.columns:
                carry[m] = carry_sig[ccy].reindex(me[m]).fillna(0.0).values * CARRY_SIGN[t]
    else:
        carry = np.zeros(len(tr))
    tr["fin"] = tr["size"] * (tr["direction"] * carry - markup_pa) / 100.0 * HOLD_BARS / FINANCING_YEAR_HOURS
    tr["net"] = tr["gross"] - tr["cost"] + tr["fin"]
    pip = tk.map(PIP_SIZE)
    tr["gross_pips"] = tr["direction"] * (tr["exit_close"] - tr["entry_open"]) / pip
    tr["cost_pips"] = tk.map(RT_COST_POINTS) / PIP_POINTS
    tr["day"] = price_day(tr["exit_ts"])
    return tr


def daily(tr: pd.DataFrame, col: str, idx: pd.DatetimeIndex) -> np.ndarray:
    if tr.empty:
        return np.zeros(len(idx))
    s = tr.groupby("day")[col].sum()
    return s.reindex(idx).fillna(0.0).values


# --------------------------------------------------------------------------- null -------------------
def eligible_bars(h1: pd.DataFrame, d1: pd.DataFrame) -> pd.DataFrame:
    """Entry bars for the null: HOLD_BARS consecutive bars from the entry bar, size and D1 SMA defined (AMENDMENT 2)."""
    n = len(h1)
    run = consec_from(h1.index, HOLD_BARS)
    i = np.flatnonzero(run)
    i = i[i + HOLD_BARS - 1 < n]
    if len(i) == 0:
        return pd.DataFrame(columns=["entry_time", "exit_ts", "size", "ret"])
    feat = asof_d1(d1_features(d1), h1.index[i])
    O, C = h1["Open"].values, h1["Close"].values
    e = pd.DataFrame({"entry_time": h1.index[i], "exit_ts": h1.index[i + HOLD_BARS - 1] + pd.Timedelta(seconds=BAR_SECONDS),
                      "vol": feat["vol"].values, "trend": feat["trend"].values,
                      "ret": C[i + HOLD_BARS - 1] / O[i] - 1.0})
    e = e[np.isfinite(e["vol"]) & (e["vol"] > 0) & np.isfinite(e["trend"])].reset_index(drop=True)
    e["size"] = np.minimum(RISK_PER_POSITION / e["vol"], MAX_POSITION)
    return e


def null_sharpes(elig: dict, counts: dict, idx: pd.DatetimeIndex) -> np.ndarray:
    """Random-entry null: per instrument the same number of long and of short trades as the strategy, same hold
    and sizing, entry bars uniformly at random among eligible bars (no trend condition); fleet GROSS Sharpe."""
    rng = np.random.default_rng(PERM_SEED)
    prep = {}
    for t, e in elig.items():
        if e.empty:
            continue
        day = price_day(e["exit_ts"])
        pos = idx.searchsorted(day.values)
        okk = (pos < len(idx))
        pos = np.where(okk, pos, 0)
        prep[t] = (pos, (e["size"].values * e["ret"].values) * okk, counts.get(t, (0, 0)))
    out = np.empty(PERM_RUNS)
    for k in range(PERM_RUNS):
        d = np.zeros(len(idx))
        for t, (pos, unit, (nl, ns)) in prep.items():
            m = min(nl + ns, len(pos))
            if m == 0:
                continue
            pick = rng.choice(len(pos), size=m, replace=False)
            sgn = np.concatenate([np.ones(min(nl, m)), -np.ones(m - min(nl, m))])
            d += np.bincount(pos[pick], weights=unit[pick] * sgn, minlength=len(idx))
        out[k] = sharpe_d(d)
    return out


# --------------------------------------------------------------------------- evaluation --------------
def evaluate(g: np.ndarray, n: np.ndarray, null: np.ndarray, idx: pd.DatetimeIndex) -> dict:
    thirds = month_thirds(idx)
    sub_gross = [sharpe_d(g[t]) for t in thirds]
    sub_net = [sharpe_d(n[t]) for t in thirds]
    sg, sn = sharpe_d(g), sharpe_d(n)
    fin = null[np.isfinite(null)]
    p95 = float(np.percentile(fin, GATE_S4_PERCENTILE)) if len(fin) else float("nan")
    pos = int(sum(bool(x > 0) for x in sub_gross))
    gates = {
        "S1": {"value": sg, "pass": bool(sg > GATE_S1_GROSS_SHARPE), "rule": f"gross Sharpe > {GATE_S1_GROSS_SHARPE}"},
        "S2": {"value": sn, "pass": bool(sn > GATE_S2_NET_SHARPE), "rule": f"net Sharpe > {GATE_S2_NET_SHARPE}"},
        "S3": {"value": pos, "pass": bool(pos >= GATE_S3_MIN_POSITIVE_SUBPERIODS),
               "rule": f"gross Sharpe > 0 in >= {GATE_S3_MIN_POSITIVE_SUBPERIODS}/{N_SUBPERIODS} sub-periods"},
        "S4": {"value": sg, "pass": bool(sg > p95), "rule": f"gross Sharpe > {GATE_S4_PERCENTILE}th pct of null ({PERM_RUNS} runs)",
               "null_p95": p95, "null_median": float(np.nanmedian(null)) if len(fin) else float("nan"),
               "pctile_of_strategy": float((fin < sg).mean() * 100) if len(fin) else float("nan")},
    }
    killed = any(not gates[k]["pass"] for k in GATES_THAT_KILL)
    return {"gates": gates, "sub_gross": sub_gross, "sub_net": sub_net, "killed": killed,
            "all_pass": all(v["pass"] for v in gates.values()), "gross_sharpe": sg, "net_sharpe": sn}


def verdict_text(ev: dict) -> str:
    if ev["killed"]:
        why = ", ".join(f"{k} ({ev['gates'][k]['rule']}: {ev['gates'][k]['value']:.3f})" for k in GATES_THAT_KILL if not ev["gates"][k]["pass"])
        return f"KILLED -- closing-rule gate(s) failed: {why}. Nothing further will be built."
    if ev["all_pass"]:
        return "ALL FOUR SCREEN GATES PASS. Nothing further is built; the owner decides on a full study."
    return "S1 and S4 pass but S2 and/or S3 fail: not killed by the closing rule, but not a pass; owner to decide."


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 17 (candlestick patterns + D1 trend filter): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    g = r["eval"]["gates"]
    gs = ", ".join(f"{k} {'PASS' if g[k]['pass'] else 'FAIL'}" for k in GATES)
    return (f"Study 17 (candlestick patterns + D1 trend filter, one-day screen, `{OUT_DIR.replace(os.sep, '/')}/FINDINGS.md`): "
            f"gross Sharpe {r['eval']['gross_sharpe']:+.3f}, net {r['eval']['net_sharpe']:+.3f}; {gs} -- "
            f"{'idea KILLED' if r['eval']['killed'] else 'not killed'}")


# --------------------------------------------------------------------------- report-only ------------
def slice_stats(tr: pd.DataFrame, idx: pd.DatetimeIndex) -> dict:
    return {"n": int(len(tr)), "gross_sharpe": sharpe_d(daily(tr, "gross", idx)), "net_sharpe": sharpe_d(daily(tr, "net", idx)),
            "gross_pips": float(tr["gross_pips"].mean()) if len(tr) else float("nan"),
            "cost_pips": float(tr["cost_pips"].mean()) if len(tr) else float("nan")}


def breakdowns(tr: pd.DataFrame, idx: pd.DatetimeIndex) -> dict:
    out = {"fleet": slice_stats(tr, idx), "per_pattern": {}, "per_instrument": {}, "per_pattern_instrument": {}}
    for p in PATTERNS:
        out["per_pattern"][p] = slice_stats(tr[tr["pattern"] == p], idx)
        for t in INSTRUMENTS:
            out["per_pattern_instrument"][f"{p}|{t}"] = slice_stats(tr[(tr["pattern"] == p) & (tr["ticker"] == t)], idx)
    for t in INSTRUMENTS:
        out["per_instrument"][t] = slice_stats(tr[tr["ticker"] == t], idx)
    return out


# --------------------------------------------------------------------------- main -------------------
def load_financing():
    sys.path.insert(0, SRC)
    import study14_combined as s14
    s9, _ = s14._lazy_imports()
    lowfreq = os.path.join(DATA_DIR, "lowfreq")          # rebuilt under the Study 17 data folder (fredgraph.csv, no key)
    fx_m = s9._load_fx_monthly(lowfreq)
    rates = s9._load_rates(lowfreq)
    common = fx_m.index.intersection(rates.index)
    carry_sig = s9._carry_signal(rates.loc[common])
    mk, mk_n = s14.parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
    return carry_sig, mk, mk_n


def run_study(h1s: dict, d1s: dict, carry_sig, markup_pa: float) -> dict:
    """Pure function of the input bars (so it can be tested on synthetic data)."""
    trades = pd.concat([build_trades(t, h1s[t], d1s[t]) for t in INSTRUMENTS], ignore_index=True)
    elig = {t: eligible_bars(h1s[t], d1s[t]) for t in INSTRUMENTS}
    trades = price_trades(trades, carry_sig, markup_pa)
    if trades.empty or all(e.empty for e in elig.values()):
        raise RuntimeError("no trades / no eligible bars: check the data")
    start = min(e["entry_time"].min() for e in elig.values() if not e.empty).normalize()
    end = max(trades["day"].max(), max(price_day(e["exit_ts"]).max() for e in elig.values() if not e.empty))
    idx = pd.bdate_range(start, end)
    flt, unf = trades[trades["filtered"]], trades
    counts = {t: (int(((flt["ticker"] == t) & (flt["direction"] > 0)).sum()), int(((flt["ticker"] == t) & (flt["direction"] < 0)).sum()))
              for t in INSTRUMENTS}
    g, n = daily(flt, "gross", idx), daily(flt, "net", idx)
    null = null_sharpes(elig, counts, idx)
    ev = evaluate(g, n, null, idx)
    return {"idx": idx, "trades": trades, "eval": ev, "null": null, "counts": counts,
            "filtered": breakdowns(flt, idx), "unfiltered": breakdowns(unf, idx),
            "pnl": {k: float(flt[k].sum()) for k in ("gross", "cost", "fin", "net")},
            "n_signals_total": int(len(unf)), "n_trades_filtered": int(len(flt))}


def main() -> None:
    os.chdir(REPO)
    h1s = {t: load_bars(t, "H1") for t in INSTRUMENTS}
    d1s = {t: load_bars(t, "D1") for t in INSTRUMENTS}
    carry_sig, mk, mk_n = load_financing()
    r = run_study(h1s, d1s, carry_sig, mk)
    idx, ev, null = r["idx"], r["eval"], r["null"]
    out = {"meta": {"sample_start": str(idx[0].date()), "sample_end": str(idx[-1].date()), "n_days": int(len(idx)),
                    "n_signals_total": r["n_signals_total"], "n_trades_filtered": r["n_trades_filtered"],
                    "fx_markup_pa": mk, "fx_markup_n": mk_n, "counts_long_short": r["counts"]},
           "eval": ev, "pnl": r["pnl"], "filtered": r["filtered"], "unfiltered": r["unfiltered"],
           "null": {"p5": float(np.nanpercentile(null, 5)), "p50": float(np.nanmedian(null)),
                    "p95": ev["gates"]["S4"]["null_p95"], "p99": float(np.nanpercentile(null, 99))}}
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(out, open(os.path.join(OUT_DIR, "results.json"), "w", encoding="utf-8"), indent=1, default=float)
    r["trades"].drop(columns=["day"]).to_csv(os.path.join(OUT_DIR, "trades.csv"), index=False)
    pd.DataFrame({"gross": daily(r["trades"][r["trades"]["filtered"]], "gross", idx),
                  "net": daily(r["trades"][r["trades"]["filtered"]], "net", idx)}, index=idx).to_csv(os.path.join(OUT_DIR, "daily_returns.csv"))
    open(os.path.join(OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(out))
    print(verdict_text(ev))
    print(json.dumps({k: ev["gates"][k] for k in GATES}, indent=1, default=float))


def _row(label: str, a: dict, b: dict) -> str:
    def r(x):
        return f"{x['n']} | {x['gross_sharpe']:+.3f} | {x['net_sharpe']:+.3f} | {x['gross_pips']:+.2f} | {x['cost_pips']:.2f}"
    return f"| {label} | {r(a)} | {r(b)} |"


def render(r: dict) -> str:
    ev, g, m = r["eval"], r["eval"]["gates"], r["meta"]
    L = ["# Study 17 -- classic H1 candlestick patterns with a D1 trend filter (ONE-DAY SCREEN)", "",
         "Auto-generated by `src/study17_candlestick.py`; no hand-entered numbers. Gates were committed in `3693813` before any result existed.", "",
         f"Sample: {m['sample_start']} .. {m['sample_end']} ({m['n_days']} weekdays). Pattern signals found: {m['n_signals_total']}; "
         f"trades kept by the D1 trend filter: {m['n_trades_filtered']}. Instruments: {', '.join(INSTRUMENTS)}. "
         f"Patterns: engulfing, pin bar, inside-bar breakout (all three counted in the multiple-testing tally: {GATES_COUNTED_IN_TALLY} gates).", "",
         "## Verdict", "", verdict_text(ev), "", "| Gate | Rule | Result |", "|---|---|---|"]
    for k in GATES:
        v = g[k]
        val = f"{v['value']}/{N_SUBPERIODS}" if k == "S3" else f"{v['value']:+.3f}"
        thr = {"S1": GATE_S1_GROSS_SHARPE, "S2": GATE_S2_NET_SHARPE}.get(k)
        extra = marginal_str(v["value"], thr) if thr is not None else ""
        if k == "S4":
            extra = f"; null p95 {v['null_p95']:+.3f}, null median {v['null_median']:+.3f}, strategy at {v['pctile_of_strategy']:.1f}th pct"
        L.append(f"| {k} | {v['rule']} | **{'PASS' if v['pass'] else 'FAIL'}** ({val}{extra}) |")
    L += ["", "Gross = price P&L only. Net = gross - Study 13a round-trip cost + financing (carry credit - broker mark-up).", "",
          f"P&L decomposition (sum of daily fractions of NAV, trend-filtered fleet): gross {r['pnl']['gross']:+.3f}, cost {-r['pnl']['cost']:+.3f}, "
          f"financing (net of mark-up) {r['pnl']['fin']:+.3f}, net {r['pnl']['net']:+.3f}.", "",
          "## Sub-periods (equal thirds by calendar month)", "", "| Sub-period | Gross Sharpe | Net Sharpe |", "|---|---|---|"]
    for i, (a, b) in enumerate(zip(ev["sub_gross"], ev["sub_net"]), 1):
        L.append(f"| {i} | {a:+.3f} | {b:+.3f} |")
    n = r["null"]
    L += ["", "## Report only (no gate)", "",
          f"- Random-entry null gross Sharpe: p5 {n['p5']:+.3f}, median {n['p50']:+.3f}, p95 {n['p95']:+.3f}, p99 {n['p99']:+.3f}.", "",
          "Columns: with D1 trend filter (the tested design) | WITHOUT the filter (same patterns, both directions). "
          "n = trades; Sharpe on the daily fleet-sized series of that slice; gross pips = mean per-trade price move in the trade direction; "
          "cost pips = Study 13a round-trip cost per trade (1 pip = 10 broker points; XAUUSD pip = 0.10 USD).", "",
          "| Slice | n | gross Sh | net Sh | gross pips | cost pips | n (no filter) | gross Sh | net Sh | gross pips | cost pips |",
          "|---|---|---|---|---|---|---|---|---|---|---|", _row("**Fleet (all patterns)**", r["filtered"]["fleet"], r["unfiltered"]["fleet"])]
    for p in PATTERNS:
        L.append(_row(f"Pattern: {p}", r["filtered"]["per_pattern"][p], r["unfiltered"]["per_pattern"][p]))
    for t in INSTRUMENTS:
        L.append(_row(f"Instrument: {t}", r["filtered"]["per_instrument"][t], r["unfiltered"]["per_instrument"][t]))
    L += ["", "### Pattern x instrument", "",
          "| Slice | n | gross Sh | net Sh | gross pips | cost pips | n (no filter) | gross Sh | net Sh | gross pips | cost pips |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in PATTERNS:
        for t in INSTRUMENTS:
            k = f"{p}|{t}"
            L.append(_row(f"{p} / {t}", r["filtered"]["per_pattern_instrument"][k], r["unfiltered"]["per_pattern_instrument"][k]))
    L += ["", "## Amendments (dated, made before any result)", ""]
    L += [f"- {d}: {t}" for d, t in AMENDMENTS] or ["- none"]
    L += ["", "## Limits and assumptions", "",
          "- Financing is pro-rated by hours held (4 h) at the Study 14 lagged policy-rate differential and median G10 mark-up; an actual swap is charged only if the 22:00 rollover is crossed, so this is an approximation and is negligible next to the spread. XAUUSD carry term = 0.",
          "- The NZD policy-rate series (FRED IRSTCI01NZM156N) was discontinued after 2024-12; it was loaded as an archival raw cache (the live-fetch staleness guard was not bypassed in code), so the NZDUSD carry term is 0 after the 3-month forward-fill. Gold has no carry term. The effect on a 4-hour hold is far below the spread.",
          "- Data: all seven instruments come from the MetaQuotes-Demo server (see the data-source amendment); prices, history depth and the server UTC offset may differ from the Study 13a broker.",
          "- Costs are the Study 13a MEDIAN round-trip cost, charged in full on every trade; the 13a p99 cost is far higher (XAUUSD especially).",
          "- Overlapping signals on one instrument stack (no netting); the three patterns often fire on the same bar.",
          "- The S4 null does not condition on the D1 trend, so it also tests whether the trend filter alone explains the result.",
          "- D1 bars are date-stamped broker-server bars; a bar dated d is treated as complete at d + 24h. The D1 file contains some Saturday-dated bars; they are used as-is.", ""]
    if r.get("bug30_note"):
        L[2:2] = [f"**{r['bug30_note']}**", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
