#!/usr/bin/env python3
"""
study25_tom_shifted_indices.py -- Study 25: confirmation of the SHIFTED turn-of-the-month window on DAX, FTSE 100 and Nikkei 225.  ONE SCREEN.

Why this study exists, stated before any result: Study 24 (US500) was KILLED (T1 t = 1.84, T2, T5 fail).  Its report-only variant, the shifted window
(days -4 to +1: entry at the close of day -5, exit at the close of day +1), looked better on US500 (net Sharpe +0.450, Welch t +2.86) -- but that variant
was chosen AFTER seeing the US500 results, so the US500 number is in-sample and is not evidence.  This study tests the SAME shifted window, fixed
now, on indices that were not used in Study 24, as a confirmation.  It is not a rescue of Study 24 and does not change Study 24's verdict.

Hypothesis ("who loses"): scheduled month-end flows (payroll contributions into retirement accounts, pension payments) lift equities around the turn of the
month regardless of price; sellers into that demand lose to anyone positioned before it.  The flows are not US-specific.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No index price has been pulled and no return computed.  The only things read before this commit
(neither is a return): the swap fields and the live quote of GER40 / UK100 / JPN225 from the MT5 terminal's symbol_info (connected server FusionMarkets-Demo; the
quotes read bid = ask = 0, spread 0, i.e. the feed was not live, so NO spread could be measured), and the Study 24 cost constants.  The implementation is added in a
LATER commit; tests/test_study25_tom_shifted_indices.py fails if the constants block changes after the gates commit.  Decisions made after results are recorded ONLY as
dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any index price is pulled)
# =============================================================================================

# ---- indices: (label, yfinance ticker, CFD symbol on the connected server, swap_long read from symbol_info) -----------
INDICES = (("DAX", "^GDAXI", "GER40", -4.67),
           ("FTSE100", "^FTSE", "UK100", -6.29),
           ("NIKKEI225", "^N225", "JPN225", -3.39))
SWAP_SERVER = "FusionMarkets-Demo"      # the terminal's connected server at the read (not MetaQuotes-Demo)
SWAP_MODE = 5                           # all three: SYMBOL_SWAP_MODE_INTEREST_CURRENT, swap_long = ANNUAL PERCENT of the position's value
SWAP_ROLLOVER3DAYS = 5                  # all three: three nights charged on Friday
SWAP_DAYS_IN_YEAR = 365
SAMPLE_START = "1990-01-01"             # first date requested; an index whose data start later is used from its first date (stated in FINDINGS)
SAMPLE_END = "2026-12-14"
# Trading days = the dates of each index's own yfinance daily bars with a non-NaN Close.  Returns are log returns of the local-currency index level (no FX).
# DAX (^GDAXI) is a PERFORMANCE (total-return) index; FTSE 100 and Nikkei 225 are price indices.  No dividend adjustment is attempted.
MIN_WINDOWS_EVALUABLE = 200             # an index with fewer monthly windows is NOT EVALUABLE: its gates are not evaluated and it does not count as passed

# ---- the shifted ToM window (fixed; no window search; same construction as Study 24, shifted) -------------------------
# Month m (the index's own calendar): day -1 = the LAST trading day L of m; days +1, +2, ... = the first trading days of m+1 (no day 0).  LONG one unit,
# entry at the CLOSE of day -5 (index L-4), exit at the CLOSE of day +1 (index L+1): window return = ln(close day +1 / close day -5) = the sum of FIVE daily
# log returns (days -4, -3, -2, -1, +1).  One trade per month; a month is used only if its day +1 is on or before SAMPLE_END.
WINDOW_ENTRY_DAY = -5
WINDOW_EXIT_DAY = 1
WINDOW_RETURNS = 5

# ---- costs (net returns): the Study 24 treatment where it can be applied, an ASSUMED flat spread where it cannot ---------
# Study 24 charged Study 22's MEASURED US500 spread by year.  No spread can be measured for these CFDs (no tick history on the demo, and the quotes read as
# bid = ask = 0).  The spread is therefore an ASSUMPTION, not a measurement: SPREAD_BP_ROUND_TRIP basis points of the mid per round trip, in EVERY year and for
# EVERY index (a little above the highest year Study 22 measured for US500, 1.84 bp), split half at the entry day and half at the exit day.  No commission is
# charged (the commission on index CFDs at this broker was not measured; Study 23 measured $4.00 per lot round trip on three FX pairs only).  Report-only
# sensitivities below show the result at 0 and at twice the assumed spread.  Gates T1 (gross) and, to a lesser degree, T4 / T5 are what the pass rule uses.
SPREAD_BP_ROUND_TRIP = 2.0
# Financing: SWAP_LONG (per index, above) as an annual percent of notional, charged per CALENDAR night from the entry date to the exit date (a weekend is three
# nights, as the Friday triple rolls it), booked on the day the night ends; the same flat rate in every year (a stated simplification).

# ---- sharpe -----------------------------------------------------------------------------------------------------
# Daily series over EVERY trading day of the index in the sample: the daily log return on days the position is held (each of the five window returns, less
# that day's share of spread and swap), 0.0 on the days it is flat.  Sharpe = mean / std * sqrt(ANN_DAYS).
ANN_DAYS = 252

# ---- sub-periods (fixed calendar blocks by the window's ENTRY month; identical to Study 24) --------------------------
SUBPERIODS = (("1990-2003", "1990-01", "2003-12"), ("2004-2016", "2004-01", "2016-12"), ("2017-2026", "2017-01", "2026-12"))
N_SUBPERIODS = len(SUBPERIODS)

# ---- GATES, applied PER INDEX (same definitions as Study 24, with five-return windows) ---------------------------------
# T1: mean window log return minus the mean log return of the BASELINE blocks; Welch t >= 2 and the difference > 0.  BASELINE = after each window, the following
#     trading days are tiled into consecutive blocks of WINDOW_RETURNS daily returns, each block ending at or before the next window's entry close; leftover days
#     are dropped; blocks never overlap each other or any window.  Gross returns.
GATE_T1_MIN_T = 2.0
# T2: net Sharpe of the window-only strategy > 0.5 after spread and financing.
GATE_T2_NET_SHARPE = 0.5
# T3: mean NET window return > 0 in >= 2 of the 3 SUBPERIODS.
GATE_T3_MIN_POSITIVE_SUBPERIODS = 2
# T4: net Sharpe > 0 over the days of the LAST sub-period (2017-2026).
GATE_T4_RECENT_NET_SHARPE = 0.0
# T5: net Sharpe must exceed the 95th percentile of NULL_DRAWS random-window strategies: for every month one random window of WINDOW_RETURNS returns, drawn
#     uniformly among that calendar month's entry closes subject to not preceding the previous drawn window's exit close and fitting inside the sample, with the
#     same costs; the draw's net Sharpe uses the same daily-series definition.
GATE_T5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 25
GATES = ("T1", "T2", "T3", "T4", "T5")
# ---- PASS RULE (the study's decision) ---------------------------------------------------------------------------
# An index PASSES when T1, T4 and T5 all pass (T2 and T3 are reported per index and registered, but are not part of the pass rule).  The CONFIRMATION SUCCEEDS
# when at least MIN_INDICES_PASS of the 3 indices pass; otherwise it FAILS and the shifted window is closed as an unconfirmed in-sample artefact.
PASS_RULE_GATES = ("T1", "T4", "T5")
MIN_INDICES_PASS = 2
GATES_COUNTED_IN_TALLY = len(GATES) * len(INDICES)   # 15: each gate is a separate test on a separate index; counted in results/gate_registry.csv
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates) ----------------------------------------------------------------------------------
# * the Pearson correlation of each index's monthly window GROSS return with the US500 window return of the SAME calendar month (US500 = Study 24's committed ^GSPC
#   closes, same shifted window), and of the three indices with each other: overlap with the US effect weakens the independence of the check;
# * per index: mean gross / net window return, the baseline mean, net Sharpe vs buy-and-hold of that index (log level return, no costs), share of days held;
# * per sub-period: mean gross and net window return per index; per-year returns per index;
# * the sensitivity of each index's net result to the assumed spread (0 and twice) and to financing (0 and twice the swap);
# * a pooled equal-weight view is NOT computed (it would hide the per-index rule).
SENSITIVITY_SPREAD_MULTIPLES = (0.0, 2.0)
SENSITIVITY_SWAP_MULTIPLES = (0.0, 2.0)
CORR_REFERENCE = "US500"

OUT_DIR = "results/study25"

# =============================================================================================
