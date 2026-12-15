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
