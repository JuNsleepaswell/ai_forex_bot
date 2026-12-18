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
