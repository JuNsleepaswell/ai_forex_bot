#!/usr/bin/env python3
"""
study33_swing_search.py -- Study 33: cost-first swing search on FX D1 (five candidate entry rules under ONE common management, plus a random-entry null).

Principle: restrict the search to trades where cost cannot dominate (spread + commission <= 5% of the stop distance), then look for an entry edge there.  Swap is not part of the
budget; it is charged in P&L for the days actually held on every trade (Study 17/27 financing model B).

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No signal has been generated and no return computed on any price data for this study.  What WAS looked at before this
commit: the D1 files' first dates, bar counts and gaps, median ATR14 per pair (to size the cost budget), the Study 13a / Study 23 cost tables.  The implementation is added in a LATER
commit; tests/test_study33_swing_search.py fails if the constants block changes after the gates commit.  The DEV window is run once and shown (descriptive); the HOLDOUT is opened ONCE
(a second run is refused) and the producing commit is recorded.  Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; reviewed and amended by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data -----------------------------------------------------------------------------------------------------------------------------------------
DATA_SOURCE = "MT5 D1 bars, MetaQuotes-Demo (second device), data/study17_demo/{T}_D1.csv; final (forming) row dropped; D1 history from 2010-01-04 to 2026-12-14"
FX_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD")      # pooled FX.  USDCHF is EXCLUDED because its D1 file is missing (a data fact, not a result-based choice)
GOLD = "XAUUSD"                                                    # reported separately, never pooled with FX
CANDIDATES = ("C1", "C2", "C3", "C4", "C5")
CANDIDATE_NAMES = {"C1": "trend pullback", "C2": "55-day breakout", "C3": "weekly momentum", "C4": "carry-filtered pullback", "C5": "range reversal"}
# Documented data hole (Step 0): USDJPY has no D1 bars for 2013-07-01..2013-07-03.  Tolerated, not repaired; indicators and hold counts use the bars that exist.

# ---- windows (by entry date; indicators use ALL earlier history, no look-ahead) --------------------------------------------------------------------------
# DEV  : entries from DEV_FIRST_ENTRY (the SMA200 warm-up decides the first usable bar) to the last entry whose full MAX_HOLD_BARS hold ends on or before DEV_LAST_EXIT.
# HOLDOUT: entries from HOLDOUT_FIRST_ENTRY to the last entry whose full MAX_HOLD_BARS hold ends on or before the last bar of the data (2026-12-14).
# A signal whose entry bar lies in a window but whose full hold does not fit in that window is dropped (counted).  Dev trades therefore never use holdout prices.
DEV_FIRST_ENTRY = "2010-01-04"
DEV_LAST_EXIT = "2019-12-31"
HOLDOUT_FIRST_ENTRY = "2020-01-02"
HOLDOUT_LAST_EXIT = "2026-12-14"
# G3 halves: the holdout window is split at its DATE midpoint = HOLDOUT_FIRST_ENTRY + (the last holdout entry date - HOLDOUT_FIRST_ENTRY) / 2; trades go to the first half if
# their entry date is on or before the midpoint.

# ---- indicators (computed on completed D1 bars; signal at the close of bar t) -----------------------------------------------------------------------------
ATR_BARS = 14                  # simple mean of the true range over the last 14 bars, true range = max(H-L, |H-C[-1]|, |L-C[-1]|)
SMA_FAST, SMA_MID, SMA_SLOW = 20, 50, 200
BREAKOUT_BARS = 55
MOMENTUM_WEEKS = 12
RANGE_SLOPE_BARS = 20
RANGE_SLOPE_ATR_MULT = 0.5
RANGE_EXTREME_BARS = 20
# C1 trend pullback: LONG if close[t] > SMA200[t] and SMA50[t] > SMA200[t] and close[t-1] < SMA20[t-1] and close[t] > SMA20[t];  SHORT = the mirror (close < SMA200, SMA50 < SMA200,
#    close[t-1] > SMA20[t-1], close[t] < SMA20[t]).
# C2 breakout: LONG if close[t] > max(close[t-55 .. t-1]); SHORT if close[t] < min(close[t-55 .. t-1]).  No trend filter.
# C3 weekly momentum: on the last D1 bar of each week (the bar after which the next bar belongs to a different ISO week), direction = sign(close[t] / close[w-12] - 1) where
#    w-12 is the last D1 bar of the week 12 entries earlier in the list of week-end bars; a zero return = no signal; entry at the next D1 open only if no position is open.
# C4 = the C1 signals, kept only in the direction whose model-B swap at entry is a CREDIT: direction x carry_differential_pa - markup_pa > 0 at the entry date (rejections counted).
# C5 range reversal: if |SMA50[t] - SMA50[t-20]| < 0.5 x ATR14[t]: SHORT if close[t] is the highest of the last 20 closes including today, LONG if it is the lowest (a flat window of
#    equal closes gives no signal); a close that is both highest and lowest gives no signal.

# ---- common management (identical for all candidates and for the null) -------------------------------------------------------------------------------------
# Entry at the OPEN of bar t+1.  SL distance sd = SL_ATR_MULT x ATR14[t], measured from the entry price; TP distance = TP_R_MULT x sd (so TP = 3 ATR).  One position per pair: a signal is
# ignored while a position is open (the position is open through its exit bar index; the next possible entry bar is the one after it).  SL and TP are checked on every bar from the entry
# bar; the SAME bar touching both = the stop is hit first; a stop fills at the worse of the stop and the bar open, a target at the better of the target and the bar open (the Study 27
# simulator `sim`, reused unchanged).  Time exit: the CLOSE of the MAX_HOLD_BARS-th D1 bar counting the entry bar as the 1st.  R = net P&L in price / sd.
SL_ATR_MULT = 1.5
TP_R_MULT = 2.0
MAX_HOLD_BARS = 20
THEORETICAL_WIN_RATE = 1.0 / (1.0 + TP_R_MULT)        # 33.3%, report-only reference

# ---- costs ----------------------------------------------------------------------------------------------------------------------------------------
# Spread: the Study 13a median round-trip spread (prop-firm evaluation account; the Fusion spread was NEVER measured, Study 23 INCOMPLETE), so this is a slightly conservative proxy; plus the
# Fusion commission measured in Study 23, $4 per lot round trip (applied to all instruments, gold included, as an ASSUMPTION), converted to price units as Study 27 `cost_price`:
#    spread_price = RT_COST_POINTS x POINT_SIZE ; commission_price = COMMISSION_USD_PER_LOT_RT / LOT_UNITS (x entry price for USDJPY and USDCAD).
# Swap (financing model B, Study 17/27): pro rata by CALENDAR days held, NO triple-swap day: days_held = (exit date - entry date) + 1, fin_price = (direction x carry_pa - markup_pa) / 100 x
#    days_held / 365 x entry, carry_pa = the policy-rate differential (X/USD convention, USDJPY and USDCAD with opposite sign, gold 0) at the month-end of the entry month, markup_pa = the
#    Study 14 median G10 mark-up (the load_financing value); a missing month = 0 carry, counted and reported.  Charged on EVERY trade for the days actually held (a credit is positive).
#    net_price = direction x (exit - entry) - spread_price - commission_price + fin_price ;  net R = net_price / sd.
RT_COST_POINTS = {"EURUSD": 6.00, "GBPUSD": 6.87, "USDJPY": 9.29, "AUDUSD": 6.72, "USDCAD": 10.66, "XAUUSD": 519.28}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3, "AUDUSD": 1e-5, "USDCAD": 1e-5, "XAUUSD": 1e-2}
COMMISSION_USD_PER_LOT_RT = 4.00
LOT_UNITS = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "USDJPY": 100_000.0, "AUDUSD": 100_000.0, "USDCAD": 100_000.0, "XAUUSD": 100.0}
QUOTE_NOT_USD = ("USDJPY", "USDCAD")
PIP_POINTS = 10                  # 1 pip = 10 broker points (gold: 0.10 USD)
# COST BUDGET: reject a signal if (spread RT + commission RT) > COST_BUDGET_FRAC x sd (price units).  Swap is NOT part of the budget.  Order of tests on a signal: outside the window or
# hold does not fit -> position already open (ignored) -> cost budget (rejected) -> [C4 only] swap sign (rejected).  Rejection counts are reported per candidate x pair x direction x reason
# (expected: about none for FX, all for gold).
COST_BUDGET_FRAC = 0.05

# ---- gates (HOLDOUT only, per candidate, trades POOLED over the 5 FX pairs, BASE cost; 5 candidates x 4 gates = 20 tests, each its own registry row) -----------
# G1 mean net R per trade > 0 AND recentred one-sided p from a BLOCK bootstrap by calendar month: the blocks are the calendar months (of the entry date) that contain at least one trade;
#    each of BOOT_DRAWS resamples draws that many blocks with replacement (seed BOOT_SEED), statistic = pooled mean net R of the resampled trades; p = share of resamples with
#    (mean* - mean_obs) >= mean_obs.  Holm across the 5 candidates: sort the p-values ascending; thresholds in that order = HOLM_THRESHOLDS; the k-th passes only if every earlier one
#    passed (stop at the first failure) and p_k < threshold_k and its observed mean is > 0.
# G2 mean net R > the NULL_PERCENTILE-th percentile of the candidate's random-entry null.  Null: NULL_DRAWS sims (seed NULL_SEED); per pair, draw the same number of LONG and SHORT trades
#    the candidate had in that pair's holdout, on random DISTINCT eligible entry days (indicators defined, entry in the window with the full hold inside it, cost budget passed); same
#    management (SL/TP/hold/same-bar rule) and the same costs and swap; overlap between null trades of a pair is ALLOWED (disclosed); statistic = pooled mean net R.  A (pair, direction)
#    with fewer eligible days than trades draws all of them.
# G3 mean net R > 0 in BOTH halves of the holdout (the date midpoint above); a half with no trades fails.
# G4 mean net R > 0 at DOUBLE costs: spread, commission and PAID swap (a negative fin_price) doubled, swap CREDITS unchanged, on the same trade set as BASE.
# MIN_TRADES_HOLDOUT = 100: a candidate with fewer pooled holdout trades is NOT EVALUABLE: all four gates fail and its G1 p-value is set to 1.
# VERDICT per candidate: CONFIRMED = G1..G4 all pass; KILLED = G1 or G2 fails; NOT CONFIRMED otherwise.
GATES = ("G1", "G2", "G3", "G4")
BOOT_DRAWS = 10_000
BOOT_SEED = 33
HOLM_THRESHOLDS = (0.01, 0.0125, 0.05 / 3, 0.025, 0.05)
NULL_DRAWS = 1000
NULL_SEED = 33
NULL_PERCENTILE = 95
COST_MULT_G4 = 2.0
MIN_TRADES_HOLDOUT = 100
GATES_COUNTED_IN_TALLY = len(GATES) * len(CANDIDATES)      # 20, registered as 20 separate rows (candidate x gate) in results/gate_registry.csv

# ---- report-only (never gates) ---------------------------------------------------------------------------------------------------------------------------
# For every candidate (and the DEV window too, descriptive): trades, win rate (net R > 0) against THEORETICAL_WIN_RATE, average win and average loss in pips and in R, financing (swap) in
# pips per trade, cost (spread + commission) as % of the stop distance, max drawdown with 1% of equity risked per trade (equity multiplied by 1 + 0.01 x net R, trades in order of exit
# bar), longest losing streak (net R <= 0, trades in order of entry), the minimum detectable mean net R at 80% power = (MDE_Z_ALPHA + MDE_Z_POWER) x the bootstrap standard error of the
# mean net R; the C1/C4 overlap; the rejection counts; the missing-carry share.  Gold is run separately with the same rules; its cost-budget run is expected to reject every signal, and a
# clearly labelled NO-BUDGET gold run is report-only.
RISK_PER_TRADE = 0.01
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study33"

# ---- statements required in results/study33/NOTE.md ----------------------------------------------------------------------------------------------------------
# Spreads are the Study 13a medians (prop-firm account) plus Fusion's measured $4/lot commission (slightly conservative; the Fusion spread was never measured); swap is the Study 17/27
# model-B financing (policy-rate differentials + the median Study 13a mark-up), not the broker's own swap table and with no triple-swap day; bars are MetaQuotes-Demo; USDCHF was
# excluded because its D1 file is missing; the USDJPY 2013-07 data hole; the null allows overlap; Holm across 5 with explicit thresholds; the DEV window was descriptive and nothing was
# changed after seeing it.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study33_swing_search.py)
# =============================================================================================
import json  # noqa: E402
from collections import Counter  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import study27_asian_sweep as s27  # noqa: E402   (sim, cost_price, carry_for reused UNCHANGED)
import study33_data as sd  # noqa: E402

DAY = pd.Timedelta(days=1)
WINDOWS = {"DEV": (DEV_FIRST_ENTRY, DEV_LAST_EXIT), "HOLDOUT": (HOLDOUT_FIRST_ENTRY, HOLDOUT_LAST_EXIT)}


# ---- indicators and signals (signal at the close of bar t; uses bars <= t only) -------------------------------------------------------------------------------
def prep(df: pd.DataFrame) -> SimpleNamespace:
    C = df["Close"]
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - C.shift(1)).abs(), (df["Low"] - C.shift(1)).abs()], axis=1).max(axis=1, skipna=False)
    atr = tr.rolling(ATR_BARS).mean()
    sma = {n: C.rolling(n).mean() for n in (SMA_FAST, SMA_MID, SMA_SLOW)}
    return SimpleNamespace(idx=df.index, dates=df.index.normalize(), O=df["Open"].to_numpy(float), H=df["High"].to_numpy(float), L=df["Low"].to_numpy(float), C=C.to_numpy(float),
                           atr=atr.to_numpy(float), sma20=sma[SMA_FAST].to_numpy(float), sma50=sma[SMA_MID].to_numpy(float), sma200=sma[SMA_SLOW].to_numpy(float),
                           max55=C.rolling(BREAKOUT_BARS).max().shift(1).to_numpy(float), min55=C.rolling(BREAKOUT_BARS).min().shift(1).to_numpy(float),
                           hi20=C.rolling(RANGE_EXTREME_BARS).max().to_numpy(float), lo20=C.rolling(RANGE_EXTREME_BARS).min().to_numpy(float),
                           slope50=(sma[SMA_MID] - sma[SMA_MID].shift(RANGE_SLOPE_BARS)).to_numpy(float))


def _sig(long_mask, short_mask) -> np.ndarray:
    out = np.zeros(len(long_mask), dtype=np.int8)
    out[np.asarray(long_mask, bool) & ~np.asarray(short_mask, bool)] = 1
    out[np.asarray(short_mask, bool) & ~np.asarray(long_mask, bool)] = -1
    return out


def c1_signals(P) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        C, s20, s50, s200 = P.C, P.sma20, P.sma50, P.sma200
        p_c, p_s20 = np.r_[np.nan, C[:-1]], np.r_[np.nan, s20[:-1]]
        lg = (C > s200) & (s50 > s200) & (p_c < p_s20) & (C > s20)
        sh = (C < s200) & (s50 < s200) & (p_c > p_s20) & (C < s20)
    return _sig(lg, sh)


def c2_signals(P) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return _sig(P.C > P.max55, P.C < P.min55)


def c3_signals(P) -> np.ndarray:
    n = len(P.C)
    out = np.zeros(n, dtype=np.int8)
    iso = P.idx.isocalendar()
    wk = (iso["year"].to_numpy().astype(np.int64) * 100 + iso["week"].to_numpy().astype(np.int64))
    is_we = np.zeros(n, bool)
    is_we[:-1] = wk[1:] != wk[:-1]                 # a week-end bar is known at its close from the calendar: the next bar belongs to another week (the last bar of the data never is)
    W = np.flatnonzero(is_we)
    for j in range(MOMENTUM_WEEKS, len(W)):
        r = P.C[W[j]] / P.C[W[j - MOMENTUM_WEEKS]] - 1.0
        out[W[j]] = 1 if r > 0 else (-1 if r < 0 else 0)
    return out


def c5_signals(P) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        flat = np.abs(P.slope50) < RANGE_SLOPE_ATR_MULT * P.atr
        rng = P.hi20 > P.lo20
        return _sig(flat & rng & (P.C <= P.lo20), flat & rng & (P.C >= P.hi20))


SIGNALS = {"C1": c1_signals, "C2": c2_signals, "C3": c3_signals, "C4": c1_signals, "C5": c5_signals}


# ---- windows ---------------------------------------------------------------------------------------------------------------------------------------------------
def entry_ok(P, first: str, last_exit: str) -> tuple:
    """(ok, doesnt_fit): ok[k] = bar k may be an entry bar (k >= 1, date >= first, the full hold k..k+MAX_HOLD_BARS-1 exists and ends on or before last_exit);
    doesnt_fit[k] = date in [first, last_exit] but the full hold does not fit."""
    n = len(P.C)
    k = np.arange(n)
    last = k + MAX_HOLD_BARS - 1
    fits = last <= n - 1
    end_dates = P.dates[np.minimum(last, n - 1)]
    inside = (P.dates >= pd.Timestamp(first)) & (P.dates <= pd.Timestamp(last_exit)) & (k >= 1)
    ok = inside & fits & (end_dates <= pd.Timestamp(last_exit))
    return ok, inside & ~ok


# ---- one trade ---------------------------------------------------------------------------------------------------------------------------------------------------
class Ctx:
    """Financing inputs.  carry_sig: DataFrame of policy-rate differentials by month-end (Study 17 convention) or None; markup_pa: the median mark-up (% p.a.); s17: object with CARRY_CCY/CARRY_SIGN."""

    def __init__(self, carry_sig, markup_pa, s17):
        self.carry_sig, self.markup_pa, self.s17 = carry_sig, float(markup_pa), s17
        self._cache = {}

    def carry(self, tk: str, date) -> float:
        key = (tk, pd.Timestamp(date).year, pd.Timestamp(date).month)
        if key not in self._cache:
            self._cache[key] = s27.carry_for(tk, date, self.carry_sig, self.s17)      # NaN = month missing
        return self._cache[key]


def pip_size(tk: str) -> float:
    return POINT_SIZE[tk] * PIP_POINTS


def sim_trade(tk: str, P, k: int, d: int, sd_: float, ctx: Ctx) -> dict:
    entry = float(P.O[k])
    last = k + MAX_HOLD_BARS - 1
    px, xi, why = s27.sim(P.O, P.H, P.L, k, last, d, entry, sd_, TP_R_MULT * sd_, P.C[last])
    xb = last if xi is None else xi
    days = (P.dates[xb] - P.dates[k]).days + 1
    carry = ctx.carry(tk, P.idx[k])
    missing = bool(np.isnan(carry))
    carry = 0.0 if missing else carry
    fin = (d * carry - ctx.markup_pa) / 100.0 * days / 365.0 * entry
    sc = s27.cost_price(tk, entry)[0]                                   # spread + commission, price units, round trip
    gross = d * (px - entry)
    fin2 = 2.0 * fin if fin < 0 else fin                                # G4: PAID swap doubled, credits unchanged
    return {"k": k, "xb": xb, "d": d, "entry": entry, "exit": float(px), "reason": why, "days": int(days), "sd": sd_, "gross": gross, "sc": sc, "fin": fin, "carry_missing": missing,
            "net": gross - sc + fin, "net2": gross - 2.0 * sc + fin2, "R": (gross - sc + fin) / sd_, "R2": (gross - 2.0 * sc + fin2) / sd_}


def swap_credit_at(tk: str, P, k: int, d: int, ctx: Ctx) -> bool:
    c = ctx.carry(tk, P.idx[k])
    c = 0.0 if np.isnan(c) else c
    return (d * c - ctx.markup_pa) > 0


# ---- a candidate over one pair and window --------------------------------------------------------------------------------------------------------------------
def run_candidate(cand: str, tk: str, P, window: str, ctx: Ctx, budget: bool = True, sig: np.ndarray | None = None) -> tuple:
    first, last_exit = WINDOWS[window]
    ok, nofit = entry_ok(P, first, last_exit)
    sig = SIGNALS[cand](P) if sig is None else sig
    rej, trades, busy = Counter(), [], -1
    for t in range(len(P.C) - 1):
        d = int(sig[t])
        if d == 0:
            continue
        k = t + 1
        side = "long" if d > 0 else "short"
        if nofit[k]:
            rej[(tk, side, "hold_does_not_fit_window")] += 1
            continue
        if not ok[k]:
            continue
        if not np.isfinite(P.atr[t]) or P.atr[t] <= 0:
            rej[(tk, side, "atr_undefined")] += 1
            continue
        if k <= busy:
            rej[(tk, side, "position_open")] += 1
            continue
        sd_ = SL_ATR_MULT * P.atr[t]
        if budget and s27.cost_price(tk, float(P.O[k]))[0] > COST_BUDGET_FRAC * sd_:
            rej[(tk, side, "cost_budget")] += 1
            continue
        if cand == "C4" and not swap_credit_at(tk, P, k, d, ctx):
            rej[(tk, side, "swap_not_credit")] += 1
            continue
        tr = sim_trade(tk, P, k, d, sd_, ctx)
        busy = tr["xb"]
        tr.update({"ticker": tk, "cand": cand, "entry_date": P.dates[k], "exit_date": P.dates[tr["xb"]], "pip": pip_size(tk)})
        trades.append(tr)
    return trades, rej


def pooled_trades(cand: str, tickers, preps: dict, window: str, ctx: Ctx, budget: bool = True) -> tuple:
    rows, rej = [], Counter()
    for tk in tickers:
        t, r = run_candidate(cand, tk, preps[tk], window, ctx, budget)
        rows += t
        rej.update(r)
    return (pd.DataFrame(rows) if rows else pd.DataFrame(columns=["R", "R2"])), rej


# ---- random-entry null -----------------------------------------------------------------------------------------------------------------------------------------
def eligible_outcomes(tk: str, P, window: str, ctx: Ctx, budget: bool = True) -> dict:
    """Every (entry bar, direction) the common management could trade in the window: indicators defined, full hold inside, cost budget passed.  Returns {+1: (R, R2), -1: (R, R2)}."""
    first, last_exit = WINDOWS[window]
    ok, _ = entry_ok(P, first, last_exit)
    out = {1: ([], []), -1: ([], [])}
    for k in np.flatnonzero(ok):
        a = P.atr[k - 1]
        if not np.isfinite(a) or a <= 0:
            continue
        sd_ = SL_ATR_MULT * a
        if budget and s27.cost_price(tk, float(P.O[k]))[0] > COST_BUDGET_FRAC * sd_:
            continue
        for d in (1, -1):
            r = sim_trade(tk, P, int(k), d, sd_, ctx)
            out[d][0].append(r["R"])
            out[d][1].append(r["R2"])
    return {d: (np.array(v[0]), np.array(v[1])) for d, v in out.items()}


def null_means(counts: dict, elig: dict, draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> np.ndarray:
    """counts[(tk, d)] = trades of the candidate; elig[(tk, d)] = array of eligible-day net R.  Each sim draws that many DISTINCT eligible days per (pair, direction) (all of them if fewer)."""
    rng = np.random.default_rng(seed)
    keys = [k for k in counts if counts[k] > 0 and len(elig.get(k, [])) > 0]
    out = np.full(draws, np.nan)
    for s in range(draws):
        tot, n = 0.0, 0
        for key in keys:
            arr = elig[key]
            m = min(counts[key], len(arr))
            tot += arr[rng.choice(len(arr), m, replace=False)].sum()
            n += m
        out[s] = tot / n if n else np.nan
    return out


# ---- statistics ----------------------------------------------------------------------------------------------------------------------------------------------------------
def month_blocks(df: pd.DataFrame) -> tuple:
    m = pd.PeriodIndex(df["entry_date"], freq="M")
    g = pd.DataFrame({"R": df["R"].to_numpy(), "m": m}).groupby("m")["R"].agg(["sum", "count"])
    return g["sum"].to_numpy(float), g["count"].to_numpy(float)


def block_bootstrap(df: pd.DataFrame, draws: int = BOOT_DRAWS, seed: int = BOOT_SEED) -> dict:
    s, n = month_blocks(df)
    mean = float(s.sum() / n.sum())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(draws, len(s)))
    boot = s[idx].sum(axis=1) / n[idx].sum(axis=1)
    return {"mean": mean, "p": float(np.mean((boot - mean) >= mean)), "se": float(boot.std(ddof=1)), "months": int(len(s))}


def holm5(p_by: dict, mean_by: dict) -> dict:
    order = sorted(p_by, key=lambda c: p_by[c])
    res, failed = {}, False
    for k, c in enumerate(order):
        thr = HOLM_THRESHOLDS[k]
        ok = (not failed) and p_by[c] < thr and mean_by[c] > 0
        failed = failed or not ok
        res[c] = {"p": p_by[c], "threshold": thr, "rank": k + 1, "pass": bool(ok)}
    return res


def max_dd_risk(df: pd.DataFrame, col: str = "R") -> float:
    if df.empty:
        return 0.0
    e = np.concatenate([[1.0], np.cumprod(1.0 + RISK_PER_TRADE * df.sort_values(["exit_date", "entry_date"], kind="stable")[col].to_numpy())])
    return float(np.max(1.0 - e / np.maximum.accumulate(e)))


def longest_losing_streak(df: pd.DataFrame) -> int:
    best = cur = 0
    for r in df.sort_values(["entry_date", "exit_date"], kind="stable")["R"].to_numpy():
        cur = 0 if r > 0 else cur + 1
        best = max(best, cur)
    return best


def describe(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"trades": 0}
    pip = df["pip"].to_numpy()
    netp, sl = df["net"].to_numpy() / pip, df["sd"].to_numpy() / pip
    win = df["R"].to_numpy() > 0
    return {"trades": int(len(df)), "win_rate": float(win.mean()), "avg_win_pips": float(netp[win].mean()) if win.any() else float("nan"), "avg_loss_pips": float(netp[~win].mean()) if (~win).any() else float("nan"),
            "avg_win_R": float(df["R"][win].mean()) if win.any() else float("nan"), "avg_loss_R": float(df["R"][~win].mean()) if (~win).any() else float("nan"),
            "mean_net_R": float(df["R"].mean()), "mean_net_R_2x": float(df["R2"].mean()), "mean_gross_R": float((df["gross"] / df["sd"]).mean()),
            "swap_pips_per_trade": float((df["fin"] / df["pip"]).mean()), "cost_pct_of_SL": float((df["sc"] / df["sd"]).mean() * 100), "mean_SL_pips": float(sl.mean()),
            "exit_stop": float((df["reason"] == "stop").mean()), "exit_target": float((df["reason"] == "target").mean()), "exit_time": float((df["reason"] == "time").mean()),
            "max_dd_1pct": max_dd_risk(df), "longest_losing_streak": longest_losing_streak(df), "carry_missing_share": float(df["carry_missing"].mean())}


def split_halves(df: pd.DataFrame, first: str, last_entry) -> tuple:
    mid = pd.Timestamp(first) + (pd.Timestamp(last_entry) - pd.Timestamp(first)) / 2
    return df[df["entry_date"] <= mid], df[df["entry_date"] > mid], mid


def evaluate(window: str, frames: dict, ctx: Ctx, tickers=sd.FX_PAIRS, budget: bool = True, with_null: bool = True, null_draws: int = NULL_DRAWS) -> dict:
    preps = {t: prep(frames[t]) for t in set(tickers)}
    elig = {}
    if with_null:
        for t in tickers:
            o = eligible_outcomes(t, preps[t], window, ctx, budget)
            for d in (1, -1):
                elig[(t, d)] = o[d][0]
    res = {}
    first, _ = WINDOWS[window]
    ok_dates = [preps[t].dates[entry_ok(preps[t], *WINDOWS[window])[0]] for t in tickers]
    last_entry = max(x.max() for x in ok_dates if len(x))
    for c in CANDIDATES:
        df, rej = pooled_trades(c, tickers, preps, window, ctx, budget)
        r = {"trades": df, "rejections": rej, "stats": describe(df), "last_entry": last_entry}
        if len(df):
            r["boot"] = block_bootstrap(df)
            a, b, mid = split_halves(df, first, last_entry)
            r["halves"] = {"mid": mid, "first": describe(a), "second": describe(b)}
            if with_null:
                counts = {(t, d): int(((df["ticker"] == t) & (df["d"] == d)).sum()) for t in tickers for d in (1, -1)}
                r["null"] = null_means(counts, elig, null_draws)
        res[c] = r
    res["_c1_c4_overlap"] = overlap(res["C1"]["trades"], res["C4"]["trades"])
    return res


def overlap(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    if a.empty or b.empty:
        return {"C1": len(a), "C4": len(b), "shared": 0}
    ka = set(zip(a["ticker"], a["entry_date"], a["d"]))
    kb = set(zip(b["ticker"], b["entry_date"], b["d"]))
    return {"C1": len(ka), "C4": len(kb), "shared": len(ka & kb)}


def gate_rows(r: dict, g1: dict) -> dict:
    st = r["stats"]
    if st["trades"] < MIN_TRADES_HOLDOUT:
        no = (False, f"NOT EVALUABLE: {st['trades']} trades", f">= {MIN_TRADES_HOLDOUT}")
        return {g: no for g in GATES}
    h, p95 = r["halves"], float(np.nanpercentile(r["null"], NULL_PERCENTILE))
    return {"G1": (g1["pass"], f"mean net R {r['boot']['mean']:+.4f}; recentred p = {r['boot']['p']:.4f}", f"Holm threshold {g1['threshold']:.4f} (rank {g1['rank']})"),
            "G2": (r["boot"]["mean"] > p95, f"mean net R {r['boot']['mean']:+.4f}", f"> null p95 {p95:+.4f}"),
            "G3": (h["first"].get("mean_net_R", -1) > 0 and h["second"].get("mean_net_R", -1) > 0, f"first {h['first'].get('mean_net_R', float('nan')):+.4f} ({h['first']['trades']} trades), second {h['second'].get('mean_net_R', float('nan')):+.4f} ({h['second']['trades']})", "both > 0"),
            "G4": (st["mean_net_R_2x"] > 0, f"mean net R at 2x cost {st['mean_net_R_2x']:+.4f}", "> 0")}


def verdict(g: dict) -> str:
    if not (g["G1"][0] and g["G2"][0]):
        return "KILLED"
    return "CONFIRMED" if all(x[0] for x in g.values()) else "NOT CONFIRMED"


# ---- reports -------------------------------------------------------------------------------------------------------------------------------------------------------------
def git_head() -> str:
    import subprocess
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit("refusing to run with uncommitted src/tests changes:\n" + dirty)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def _f(x, nd=3, sign=True):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


def stat_table(res: dict, title_extra: str = "") -> list:
    L = ["| Candidate | trades | win rate (vs 33.3%) | avg win pips / R | avg loss pips / R | mean gross R | mean net R | mean net R at 2x cost | swap pips/trade | cost % of SL | max DD at 1% risk | longest losing streak | exits: stop / target / time |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in CANDIDATES:
        s = res[c]["stats"]
        if s["trades"] == 0:
            L.append(f"| {c} {CANDIDATE_NAMES[c]} | 0 | | | | | | | | | | | |")
            continue
        L.append(f"| {c} {CANDIDATE_NAMES[c]} | {s['trades']} | {s['win_rate'] * 100:.1f}% | {_f(s['avg_win_pips'], 1)} / {_f(s['avg_win_R'], 2)} | {_f(s['avg_loss_pips'], 1)} / {_f(s['avg_loss_R'], 2)} | {_f(s['mean_gross_R'], 4)} | "
                 f"{_f(s['mean_net_R'], 4)} | {_f(s['mean_net_R_2x'], 4)} | {_f(s['swap_pips_per_trade'], 2)} | {s['cost_pct_of_SL']:.2f}% | {s['max_dd_1pct'] * 100:.1f}% | {s['longest_losing_streak']} | "
                 f"{s['exit_stop'] * 100:.0f}% / {s['exit_target'] * 100:.0f}% / {s['exit_time'] * 100:.0f}% |")
    return L


def per_pair_table(res: dict) -> list:
    L = ["| Candidate | " + " | ".join(sd.FX_PAIRS) + " |", "|---|" + "---|" * len(sd.FX_PAIRS)]
    for c in CANDIDATES:
        df = res[c]["trades"]
        cells = []
        for t in sd.FX_PAIRS:
            g = df[df["ticker"] == t] if len(df) else df
            cells.append(f"{len(g)} / {g['R'].mean():+.3f}" if len(g) else "0")
        L.append(f"| {c} | " + " | ".join(cells) + " |")
    return L


def rejection_table(res: dict, title: str) -> list:
    L = [f"### {title}", "", "| Candidate | pair | side | reason | count |", "|---|---|---|---|---|"]
    n = 0
    for c in CANDIDATES:
        for (tk, side, why), v in sorted(res[c]["rejections"].items()):
            if why in ("cost_budget", "swap_not_credit", "hold_does_not_fit_window", "atr_undefined"):
                L.append(f"| {c} | {tk} | {side} | {why} | {v} |")
                n += 1
    if n == 0:
        L.append("| (none) | | | | 0 |")
    return L


def descriptive_block(res: dict) -> list:
    L = ["| Candidate | mean net R | block-bootstrap recentred p (descriptive) | null p95 | mean above null p95? | bootstrap SE | MDE (mean net R, 80% power) |", "|---|---|---|---|---|---|---|"]
    for c in CANDIDATES:
        r = res[c]
        if "boot" not in r:
            L.append(f"| {c} | no trades | | | | | |")
            continue
        p95 = float(np.nanpercentile(r["null"], NULL_PERCENTILE)) if "null" in r else float("nan")
        L.append(f"| {c} | {_f(r['boot']['mean'], 4)} | {r['boot']['p']:.4f} | {_f(p95, 4)} | {'yes' if r['boot']['mean'] > p95 else 'no'} | {r['boot']['se']:.4f} | {(MDE_Z_ALPHA + MDE_Z_POWER) * r['boot']['se']:.4f} |")
    return L


def gold_block(frames: dict, ctx: Ctx, window: str) -> list:
    L = []
    for budget, lab in ((True, "WITH the cost budget (the study's rule)"), (False, "NO budget -- report-only, violates the cost budget")):
        res = evaluate(window, frames, ctx, tickers=(sd.GOLD,), budget=budget, with_null=False)
        L += ["", f"### Gold (XAUUSD) {lab}", ""] + stat_table(res) + [""] + rejection_table(res, "Gold rejection counts")
    return L


def render_dev(res: dict, dsum: pd.DataFrame, gold: list, commit: str) -> str:
    L = ["# Study 33 -- DEV window (descriptive only): FINDINGS", "",
         f"Auto-generated by `src/study33_swing_search.py --dev`; no hand-entered numbers.  Constants frozen in the gates commit; this run's code commit: `{commit}`.  The DEV window is {DEV_FIRST_ENTRY} .. {DEV_LAST_EXIT} (entries need a full "
         f"{MAX_HOLD_BARS}-bar hold inside it).  Nothing here is a gate; no rule, parameter or cost may change after seeing it; the HOLDOUT ({HOLDOUT_FIRST_ENTRY} onward) has not been opened.", "",
         "Pooled over the five FX pairs (EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD); R = net P&L / stop distance (1.5 x ATR14); TP = 2 R before costs; costs = Study 13a spread + $4/lot commission + model-B financing for the days held.", "",
         "## All candidates, DEV (descriptive)", ""] + stat_table(res) + ["", "## Descriptive significance (NOT gates)", ""] + descriptive_block(res) + \
        ["", "## Trades and mean net R per pair (trades / mean net R)", ""] + per_pair_table(res) + ["", f"C1 vs C4 overlap (same pair, entry date, direction): {res['_c1_c4_overlap']}", ""] + rejection_table(res, "Rejection counts (FX, DEV)") + gold + \
        ["", "## Data", "", dsum.to_string(index=False)]
    return "\n".join(L) + "\n"


def tables_csv(res: dict, window: str) -> pd.DataFrame:
    rows = []
    for c in CANDIDATES:
        s = dict(res[c]["stats"])
        s.update({"window": window, "candidate": c})
        if "boot" in res[c]:
            s.update({"boot_p": res[c]["boot"]["p"], "boot_se": res[c]["boot"]["se"], "null_p95": float(np.nanpercentile(res[c]["null"], NULL_PERCENTILE)) if "null" in res[c] else np.nan})
        rows.append(s)
    return pd.DataFrame(rows)


def load_ctx():
    import study17_candlestick as s17
    carry_sig, mk, _ = s17.load_financing()
    return Ctx(carry_sig, mk, s17)


def run_dev() -> None:
    commit = git_head()
    os.chdir(REPO)
    frames, ctx = sd.load_all(), load_ctx()
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    res = evaluate("DEV", frames, ctx)
    gold = gold_block(frames, ctx, "DEV")
    tables_csv(res, "DEV").to_csv(os.path.join(out, "dev_tables.csv"), index=False)
    rows = [{"candidate": c, "pair": k[0], "side": k[1], "reason": k[2], "count": v} for c in CANDIDATES for k, v in res[c]["rejections"].items()]
    pd.DataFrame(rows).to_csv(os.path.join(out, "dev_rejections.csv"), index=False)
    text = render_dev(res, sd.summary(frames), gold, commit)
    open(os.path.join(out, "DEV_FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(text)
    print(text)


def charts(res: dict, out: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for c in CANDIDATES:
        df = res[c]["trades"]
        if len(df):
            d = df.sort_values(["exit_date", "entry_date"], kind="stable")
            ax.plot(d["exit_date"], np.cumprod(1 + RISK_PER_TRADE * d["R"].to_numpy()), label=f"{c} {CANDIDATE_NAMES[c]}")
    ax.set_title("Holdout equity at 1% risk per trade (trades in order of exit; start 1.0)"); ax.legend(fontsize=8); ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(os.path.join(out, "equity_holdout.png"), dpi=130); plt.close(fig)


def update_registry(gates: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    for i, ln in enumerate(lines):
        for c in CANDIDATES:
            for g in GATES:
                if ln.startswith('"Study 33') and f" {c} " in ln and f" {g} (" in ln:
                    ok, val, thr = gates[c][g]
                    lines[i] = ln[:-1] + f"; HOLDOUT {'PASS' if ok else 'FAIL'}: {val.replace(chr(34), '')} vs {thr}" + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


def render_holdout(res: dict, gates: dict, verd: dict, g1: dict, gold: list, dsum, commit: str) -> str:
    L = ["# Study 33 -- cost-first FX D1 swing search, HOLDOUT: FINDINGS", "",
         f"Auto-generated by `src/study33_swing_search.py --holdout` from the single HOLDOUT run; no hand-entered numbers.  Constants frozen in the gates commit.  Producing commit: `{commit}`.",
         f"Holdout entries {HOLDOUT_FIRST_ENTRY} .. last entry with a full hold by {HOLDOUT_LAST_EXIT}; pooled five FX pairs; BASE cost.", "", "## Verdicts", "",
         "| Candidate | trades | verdict | gates passed | mean net R | MDE (mean net R, 80% power) |", "|---|---|---|---|---|---|"]
    for c in CANDIDATES:
        s = res[c]["stats"]
        L.append(f"| {c} {CANDIDATE_NAMES[c]} | {s['trades']} | **{verd[c]}** | {sum(x[0] for x in gates[c].values())}/4 | {_f(s.get('mean_net_R'), 4)} | "
                 f"{_f((MDE_Z_ALPHA + MDE_Z_POWER) * res[c]['boot']['se'], 4) if 'boot' in res[c] else 'n/a'} |")
    for c in CANDIDATES:
        L += ["", f"## {c} {CANDIDATE_NAMES[c]}", "", "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
        for g, (ok, val, thr) in gates[c].items():
            L.append(f"| {g} | {'PASS' if ok else 'FAIL'} | {val} | {thr} |")
    L += ["", "## Report-only: all candidates, HOLDOUT", ""] + stat_table(res) + ["", "## Trades / mean net R per pair", ""] + per_pair_table(res) + \
        ["", f"C1 vs C4 overlap: {res['_c1_c4_overlap']}", ""] + rejection_table(res, "Rejection counts (FX, HOLDOUT)") + gold + ["", "## Data", "", dsum.to_string(index=False)]
    return "\n".join(L) + "\n"


def render_note(verd: dict, commit: str) -> str:
    vs = "; ".join(f"{c} {CANDIDATE_NAMES[c]}: {verd[c]}" for c in CANDIDATES)
    return f"""# Study 33 NOTE

**Question.** After restricting the search to trades where spread + commission is at most 5% of the stop distance, does any of five simple D1 entry rules (trend pullback, 55-day breakout, weekly momentum, carry-filtered pullback, range reversal) beat random entries under the same management and costs?

**Verdict (HOLDOUT, opened once):** {vs}.

**Producing commit:** `{commit}`.  Gates and constants frozen in the gates commit; DEV was run once and shown (descriptive) before the holdout; nothing was changed after seeing either.

**Cost model.** Spreads are the Study 13a medians (prop-firm evaluation account) plus Fusion's measured $4/lot round-trip commission: slightly conservative, because the Fusion spread was never measured.  Swap is the Study 17/27 model-B financing (policy-rate differentials by month plus the median Study 13a mark-up), pro rata by calendar days held, no triple-swap day: it is not the broker's own swap table.  The cost budget uses spread + commission only; swap is charged in P&L on every trade.

**Data.** MetaQuotes-Demo D1 bars (data/study17_demo, git-ignored).  USDCHF was excluded before any result because its D1 file is missing (a data fact, not a result-based choice).  USDJPY has a documented hole 2013-07-01..03 (not repaired).  Gold is reported separately.

**Limitations.** The null allows overlapping trades within a pair; bars and costs come from different venues; about seven holdout years of D1 data means low power (the MDE is in FINDINGS); five pairs are highly correlated through USD; five candidates tested with Holm across five.
"""


def run_holdout() -> None:
    commit = git_head()
    os.chdir(REPO)
    out = os.path.join(REPO, OUT_DIR)
    if os.path.exists(os.path.join(out, "holdout_gates.csv")):
        raise SystemExit("the HOLDOUT has already been run once; it is not rerun")
    frames, ctx = sd.load_all(), load_ctx()
    dsum = sd.summary(frames)
    res = evaluate("HOLDOUT", frames, ctx)
    p_by, m_by = {}, {}
    for c in CANDIDATES:
        ev = res[c]["stats"]["trades"] >= MIN_TRADES_HOLDOUT
        p_by[c] = res[c]["boot"]["p"] if ev else 1.0
        m_by[c] = res[c]["boot"]["mean"] if ev else float("-inf")
    g1 = holm5(p_by, m_by)
    gates = {c: gate_rows(res[c], g1[c]) for c in CANDIDATES}
    verd = {c: ("KILLED" if res[c]["stats"]["trades"] < MIN_TRADES_HOLDOUT else verdict(gates[c])) for c in CANDIDATES}
    gold = gold_block(frames, ctx, "HOLDOUT")
    os.makedirs(out, exist_ok=True)
    pd.DataFrame([{"candidate": c, "gate": g, "pass": ok, "value": v, "threshold": t} for c in CANDIDATES for g, (ok, v, t) in gates[c].items()]).to_csv(os.path.join(out, "holdout_gates.csv"), index=False)
    tables_csv(res, "HOLDOUT").to_csv(os.path.join(out, "holdout_tables.csv"), index=False)
    pd.DataFrame([{"candidate": c, "pair": k[0], "side": k[1], "reason": k[2], "count": v} for c in CANDIDATES for k, v in res[c]["rejections"].items()]).to_csv(os.path.join(out, "holdout_rejections.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_holdout(res, gates, verd, g1, gold, dsum, commit))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note(verd, commit))
    charts(res, out)
    update_registry(gates)
    print(open(os.path.join(out, "FINDINGS.md"), encoding="utf-8").read())


if __name__ == "__main__":
    if "--holdout" in sys.argv:
        run_holdout()
    elif "--dev" in sys.argv:
        run_dev()
    else:
        raise SystemExit("usage: study33_swing_search.py --dev | --holdout (the holdout is opened once, only after the owner's go)")
