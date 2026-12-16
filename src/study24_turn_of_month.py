#!/usr/bin/env python3
"""
study24_turn_of_month.py -- Study 24: the turn-of-the-month (ToM) effect in US500.  ONE SCREEN.

Hypothesis ("who loses"), stated before any result: scheduled month-end flows (payroll contributions into retirement accounts, pension
payments) push US equities up around the turn of the month regardless of price; sellers into that demand lose to anyone positioned before it.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No return has been computed and no price file has been pulled.  The only
things read before this commit (neither is a return): the US500 swap fields from the MT5 terminal (symbol_info), and the per-year measured cost
already committed by Study 22 (results/study22/results.json, by_year[].cost_bp).  The implementation is added in a LATER commit;
tests/test_study24_turn_of_month.py fails if the constants block changes after the gates commit.  Decisions made after results are recorded
ONLY as dated AMENDMENTS outside the constants block.  If T1, T4 or T5 fails the idea is KILLED.

Three points in the brief were ambiguous; they are resolved here, BEFORE any return, and listed so they can be challenged:
  1. "5-day windows": the ToM window (days -1 to +3, there is no day 0) is FOUR daily returns (-1, +1, +2, +3) between FIVE closes (day -2
     close to day +3 close).  Every comparison window below therefore has the SAME length: four daily returns.
  2. "sub-periods" and "the most recent sub-period (2017-2026)": equal thirds of 1990-2026 would end in 2014, not 2017, so the three
     sub-periods are FIXED calendar blocks (SUBPERIODS below); the last is 2017-2026.
  3. The swap was read from the terminal as connected (FusionMarkets-Demo), not from MetaQuotes-Demo as the brief assumed: the terminal is no
     longer logged into MetaQuotes-Demo.  The server is recorded in the constants and in FINDINGS; a report-only sensitivity shows the result at
     zero financing and at twice the swap.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any return is computed)
# =============================================================================================

# ---- instruments and data -------------------------------------------------------------------------------------
SIGNAL_TICKER = "^GSPC"                 # S&P 500 daily closes from yfinance (price index; dividends not included)
SAMPLE_START = "1990-01-01"             # first ^GSPC date requested
SAMPLE_END = "2026-12-14"               # last complete ^GSPC day when the data are pulled (as in Study 22)
# Trading days = the dates of ^GSPC daily bars with a non-NaN Close (NYSE sessions); the file is committed with the implementation commit.
TRADED_INSTRUMENT = "US500"             # the CFD the cost data describe; returns are computed on ^GSPC closes (the CFD tracks it, Study 22 validation r = 0.975)

# ---- the ToM window (fixed; no window search) ------------------------------------------------------------------
# Month m: day -1 = the LAST trading day of m; days +1, +2, +3 = the first three trading days of m+1 (no day 0).  Position: LONG one unit of
# notional, entered at the CLOSE of day -2 (the trading day before the last one), exited at the CLOSE of day +3.  Window return =
# ln(close day +3 / close day -2) = the sum of four daily log returns (days -1, +1, +2, +3).  One trade per month; the last month is
# used only if its day +3 is on or before SAMPLE_END.
WINDOW_ENTRY_DAY = -2
WINDOW_EXIT_DAY = 3
WINDOW_RETURNS = 4                      # daily returns in the window (days -1, +1, +2, +3); every comparison window has this length
VARIANT_ENTRY_DAY = -5                  # REPORT-ONLY earlier-shifted window: days -4 .. +1 (five returns), entry close day -5, exit close day +1
VARIANT_EXIT_DAY = 1

# ---- costs (net returns) ---------------------------------------------------------------------------------------
# Spread: the US500 round-trip cost in bp of the mid for the calendar year of the ENTRY date, taken from Study 22's measurement
# (results/study22/results.json -> instruments.US500.by_year[].cost_bp, the median over days of the mean of the entry and exit spreads at
# 15:30 / 16:00 ET, MetaQuotes-Demo).  Years before 2017 (no tick history): the MAXIMUM by-year cost over 2017-2026 (conservative, stated).
# The cost is split half at the entry day and half at the exit day.  No commission (index CFD, as in Study 22).
COST_BEFORE_FIRST_MEASURED_YEAR = "max_by_year"
COST_SOURCE = "results/study22/results.json instruments.US500.by_year[].cost_bp"
# Financing: swap LONG read from MT5 symbol_info("US500") before this commit (read-only, no price or return looked at):
SWAP_SERVER = "FusionMarkets-Demo"      # the terminal's connected server at the read; NOT MetaQuotes-Demo (see point 3 above)
SWAP_LONG = -6.44                       # symbol_info.swap_long
SWAP_SHORT = 2.02                       # symbol_info.swap_short (not used: the strategy is long only)
SWAP_MODE = 5                           # SYMBOL_SWAP_MODE_INTEREST_CURRENT: swap_long is an ANNUAL PERCENT of the position's current value
SWAP_ROLLOVER3DAYS = 5                  # weekday (0 = Sunday) on which three nights are charged: Friday
# Charge = SWAP_LONG / 100 * nights / 365 of notional, where nights = the number of CALENDAR days from the entry date to the exit date (a weekend
# is therefore three nights, as the Friday triple rolls it).  The same flat rate is applied to EVERY year, including years in which rates
# were different (a stated simplification; the zero-financing and double-swap sensitivities below are report-only).  Each night's charge is
# booked on the day the night ends.
SWAP_DAYS_IN_YEAR = 365

# ---- sharpe -----------------------------------------------------------------------------------------------------
# Daily series over EVERY ^GSPC trading day in the sample: the daily log return on days the position is held (each of the four window
# returns, less that day's share of spread and swap), 0.0 on the days it is flat.  Sharpe = mean / std * sqrt(ANN_DAYS) of that series.
ANN_DAYS = 252

# ---- sub-periods (fixed calendar blocks by the window's ENTRY month) ---------------------------------------------
SUBPERIODS = (("1990-2003", "1990-01", "2003-12"), ("2004-2016", "2004-01", "2016-12"), ("2017-2026", "2017-01", "2026-12"))
N_SUBPERIODS = len(SUBPERIODS)

# ---- GATES (all on the ToM window, full sample unless stated) -----------------------------------------------------
# T1: mean ToM-window log return minus the mean log return of the BASELINE windows; Welch t-statistic >= 2 and the difference > 0.
#     BASELINE = for each month, the trading days from day +4 to day -2 are tiled, starting right after the ToM window, into consecutive
#     blocks of WINDOW_RETURNS daily returns (a block is the ln of its last close over the close before its first day); leftover days that do
#     not fill a block are dropped.  Blocks never overlap each other or any ToM window, so the observations are not overlapping.
GATE_T1_MIN_T = 2.0
# T2: net Sharpe of the ToM-only strategy > 0.5 after spread and financing.
GATE_T2_NET_SHARPE = 0.5
# T3: net window return > 0 (mean over the windows entered in the sub-period) in >= 2 of the 3 SUBPERIODS.
GATE_T3_MIN_POSITIVE_SUBPERIODS = 2
# T4: net Sharpe > 0 in the LAST sub-period (2017-2026, the CFD era).
GATE_T4_RECENT_NET_SHARPE = 0.0
# T5: the strategy's NET Sharpe must exceed the 95th percentile of NULL_DRAWS random-window strategies.  One null draw: for EVERY month, a
#     random start is drawn uniformly among the month's trading days such that a window of WINDOW_RETURNS returns (same entry-to-exit holding
#     length, same costs: that year's spread, swap for the actual calendar nights) fits inside the sample; each month holds one such window; the
#     draw's net Sharpe is computed on the same daily-series definition as above.
GATE_T5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 24
GATES = ("T1", "T2", "T3", "T4", "T5")
GATES_THAT_KILL = ("T1", "T4", "T5")    # CLOSING RULE: if T1, T4 or T5 fails the idea is KILLED; record and stop
GATES_COUNTED_IN_TALLY = len(GATES)     # five gates registered in results/gate_registry.csv, counted even if the idea is killed
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates) ----------------------------------------------------------------------------------
# * the earlier-shifted variant window (days -4 .. +1), same statistics (mean gross / net window return, net Sharpe, T1-style t);
# * the strategy's net Sharpe versus buy-and-hold ^GSPC (log price return, no financing, no costs) over the same days, and the share of days held;
# * per-year gross and net returns of the strategy (sum of the window log returns entered in the year);
# * the end-of-month reversal reference: r_last = the log return over the last five trading days of the month, r_next = the log return of the
#   next calendar month; the Pearson correlation and the OLS slope (HAC-free t) of r_next on r_last, and the share of months with opposite signs;
# * sensitivities of the net result: zero financing, twice the swap;
# * the gross (cost-free) numbers beside every net one.
SENSITIVITY_SWAP_MULTIPLES = (0.0, 2.0)

OUT_DIR = "results/study24"

# =============================================================================================
