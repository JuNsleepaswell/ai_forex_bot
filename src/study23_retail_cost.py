#!/usr/bin/env python3
"""
study23_retail_cost.py -- Study 23: retail broker cost re-check (Fusion Markets Zero, demo).

Purpose, stated before any measurement: Study 18's XGBoost features baseline had a positive GROSS edge on two pairs (USDJPY +0.533 and
USDCAD +0.750 pips per trade, 4-bar hold) that lost to the Study 13a cost (0.929 and 1.066 pips), but Study 13a was an expired prop-firm
evaluation account whose execution was likely simulated.  This study measures the real all-in cost (hour-weighted spread + commission)
on a retail broker's demo account and asks whether either edge can clear it.  It does NOT start a forward test: if the gate passes, the
margin and the implied net Sharpe are reported to the owner first.

STATUS OF THIS FILE AT FIRST COMMIT: constants and the decision rule ONLY.  Nothing on the Fusion server has been measured (no ticks read,
no order placed) and Study 18's XGBoost trades have not been regenerated.  What WAS read before this commit: the committed Study 18
FINDINGS (gross edges and the Study 13a costs, public numbers) and, read-only, the account's mode (demo, hedging, USD) and the symbols'
swap fields; no price, spread or commission was looked at.  tests/test_study23_retail_cost.py fails if the constants block changes
after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any measurement)
# =============================================================================================

# ---- account guard: abort (before any tick read or order) unless ALL three hold -----------------------------------
REQUIRED_SERVER = "FusionMarkets-Demo"
REQUIRED_TRADE_MODE = 0                 # mt5.ACCOUNT_TRADE_MODE_DEMO
REQUIRED_MARGIN_MODE = 2                # mt5.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING
# There is no bypass flag or environment variable.  The account login is never pinned, printed, logged or written to any file.
BROKER_NOTE = "Fusion Markets demo account (Zero account type), created 2026-12-16"

# ---- instruments -----------------------------------------------------------------------------------------------
GATED_PAIRS = ("USDJPY", "USDCAD")      # C1 is evaluated on these two
REFERENCE_PAIR = "EURUSD"               # measured and reported, never gated
ALL_SYMBOLS = GATED_PAIRS + (REFERENCE_PAIR,)
PIP_SIZE = {"USDJPY": 0.01, "USDCAD": 0.0001, "EURUSD": 0.0001}        # price units per pip
PIP_POINTS = 10                         # 1 pip = 10 points on every symbol here (3- and 5-digit quotes)
CONTRACT_SIZE = 100_000                 # units of base currency per lot
QUOTE_CCY = {"USDJPY": "JPY", "USDCAD": "CAD", "EURUSD": "USD"}

# ---- gross edge to beat: Study 18 XGBoost features baseline, median over 5 seeds, pips per trade (committed FINDINGS) ----
GROSS_EDGE_PIPS = {"USDJPY": 0.533, "USDCAD": 0.750}
STUDY18_TRADES = {"USDJPY": 19672, "USDCAD": 16171}      # trade counts of that run; the regenerated trade list must reproduce them
HOLD_BARS = 4                           # Study 18: entry at the open of bar t+1, exit at the close of bar t+4 (H1 bars)
STUDY13A_COST_PIPS = {"USDJPY": 0.929, "USDCAD": 1.066}  # the assumption being re-checked (expired prop-firm account), for reference

# ---- measurement 1: tick history ---------------------------------------------------------------------------------
MIN_TRADING_DAYS = 10                   # fewer distinct trading days than this for any of the three symbols -> measurement INCOMPLETE
REQUEST_DAYS = 60                       # calendar days of ticks requested ("as many recent days as the server provides", capped here)
WEEKEND_RULE = "drop ticks whose UTC weekday is Saturday or Sunday; keep ticks with ask > bid only"
# Per-session statistics and the session-weighted median are broker_cost_audit._compute_spread_stats (tick-weighted medians; the
# Rollover bucket is excluded from the session-weighted figure).  p90 is the 90th percentile of the same non-rollover ticks.

# ---- measurement 2: signal-hour spread ---------------------------------------------------------------------------
# Hour weights come from the regenerated Study 18 XGBoost trade list (median-seed independent: ALL five seeds pooled).  Each trade
# contributes its ENTRY moment and its EXIT moment, weight 1/2 each, as a UTC hour-of-day (the MetaQuotes-Demo server clock of the
# Study 18 bars is mapped to UTC with the Study 22 rule: Eastern+7 following US daylight saving until 2022-06-30, UTC+2/+3 following EU
# daylight saving after).  The signal-hour spread is the weighted median of the pooled tick spreads: every tick in UTC hour h carries
# weight w_h / n_h (n_h = number of ticks in that hour on the Fusion server), so each hour counts in proportion to its weight.
# A round trip pays one full quoted spread (half at entry, half at exit), so this single number is the spread part of the cost.
SPREAD_STAT = "weighted median"         # the gate uses the median; p90 and the unweighted session-weighted median are report-only

# ---- measurement 3: commission (3 minimum-lot round trips per symbol, market in then market out) -----------------------
N_ROUND_TRIPS = 3
HOLD_SECONDS = 5                        # seconds between the entry fill and the exit order
ORDER_VOLUME = "symbol_info.volume_min"
MAGIC = 230_023
COMMISSION_GROUPING = "history_deals_get filtered to the position_id of OUR position (Bug #23); sum of |commission| over its IN and OUT deals"
COMMISSION_STAT = "median over the 3 round trips of (round-trip commission in account currency / lots)"
MIN_SUCCESSFUL_ROUND_TRIPS = 3          # fewer for a gated pair -> its commission is unmeasured -> C1 INCOMPLETE; never filled from a website

# ---- measurement 4: conversion to pips ----------------------------------------------------------------------------
# pip value per lot in USD = CONTRACT_SIZE * PIP_SIZE / rate for USD-base pairs (USDJPY, USDCAD: rate = mid of the newest tick at
# measurement time); EURUSD = 10.  commission_pips = commission per lot (USD) / pip value per lot (USD).
# ALL_IN_COST_PIPS = signal-hour median spread (pips) + commission (pips), per round trip.

# ---- measurement 5: swap, for reference ---------------------------------------------------------------------------
# symbol_info.swap_long / swap_short are reported with swap_mode as read.  A Study 18 trade "crosses rollover" if the interval from its
# entry moment to its exit moment contains 17:00 America/New_York (the FX day roll).  The count and share are reported per pair.

# ---- decision rule (gate C1) ----------------------------------------------------------------------------------------
# A pair PASSES if ALL_IN_COST_PIPS < GROSS_EDGE_PIPS for that pair (a cost equal to the edge fails).
# C1 PASSES if at least one of GATED_PAIRS passes; C1 FAILS if both fail.
#   C1 FAILS  -> forward test CLOSED: no retail broker found is cheap enough.  Stop.
#   C1 PASSES -> report the margin (gross edge - all-in cost, pips) and the implied net Sharpe of the regenerated Study 18 trade list
#                re-costed at the measured all-in cost; do NOT start a forward test; show the owner first.
# C1 is INCOMPLETE (neither pass nor fail, not a closing result) if the guard fails, fewer than MIN_TRADING_DAYS days are available for
# any symbol, commission is unmeasured for a gated pair, or the regenerated trade list does not reproduce STUDY18_TRADES and the gross
# edges (STUDY18_REPRO_TOL below).  A pair that cannot be costed is never assumed to pass or fail.
GATES = ("C1",)
GATES_COUNTED_IN_TALLY = 1
GATES_THAT_KILL = ("C1",)               # fail -> forward test closed
STUDY18_REPRO_TOL = {"trades_rel": 0.005, "edge_pips_abs": 0.005}   # regenerated counts within 0.5%, gross edges within 0.005 pips

# ---- implied net Sharpe (only if C1 passes; report-only) ------------------------------------------------------------
# Study 18 sizing and financing are used unchanged (study17_candlestick.price_trades); the cost term is replaced by size * ALL_IN_COST_PIPS
# * pip / entry_open per trade.  One daily series per pair (P&L assigned to the exit day, weekdays), Sharpe = mean/std(ddof=1)*sqrt(252),
# median over the 5 seeds.
ANN_DAYS = 252
N_SEEDS = 5
OUT_DIR = os.path.join("results", "study23")
DATA_NOTES = (
    "Broker entity and server: Fusion Markets demo account on server FusionMarkets-Demo, created 2026-12-16.",
    "Demo pricing may differ from live pricing (spreads, commission and fills).",
    "Study 18's gross edges were measured on MetaQuotes-Demo bar data, not on Fusion Markets prices.",
)
