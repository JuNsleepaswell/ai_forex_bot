#!/usr/bin/env python3
"""
study15_cot.py -- Study 15: retail / small-trader positioning as a CONTRARIAN FX signal.  ONE-DAY SCREEN.

Hypothesis ("who loses"), stated before any result: most retail FX traders lose money.  If their
aggregate positioning is wrong on DIRECTION (not just on costs), betting against crowded
small-trader positioning earns a return.  Pre-committed direction: CONTRARIAN.  The sign is never
flipped after the results; the opposite (trend-following) sign is report-only.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the closing rule ONLY.  No signal has
been computed.  The implementation is added in a LATER commit; git history is the evidence that
the gates preceded the results, and tests/test_study15_cot.py fails if the constants block changes
after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside
the constants block.  If S1 or S4 fails the idea is KILLED; if all four pass nothing further is built
until the owner decides on a full study.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-14; committed BEFORE any result is computed)
# =============================================================================================

# ---- data -----------------------------------------------------------------------------------
# CFTC Commitments of Traders, LEGACY, FUTURES-ONLY, official CFTC historical files (annual.txt /
# FUT86_16.txt).  Small traders = the "Nonreportable Positions (All)" long and short columns.
# Contract codes are stable per currency through the whole history (only exchange/name labels change).
COT_CONTRACT_CODES = {"EUR": "099741", "GBP": "096742", "JPY": "097741", "AUD": "232741",
                      "CAD": "090741", "CHF": "092741", "NZD": "112741"}
COT_LONG_COL = "Nonreportable Positions-Long (All)"
COT_SHORT_COL = "Nonreportable Positions-Short (All)"
SAMPLE_START_YEAR = 2004          # COT rows from 2004 on (data is complete from then; NZD has 2004-06 gaps)
# AUD's daily price series (data/lowfreq/fx_daily.csv) only starts 2006-05-16: AUD is traded from then.
# No backfill of any series.  Dukascopy SWFX sentiment: NOT obtained / not scraped (terms of use).

# ---- signal (fixed before running; NOT to be tuned) ------------------------------------------
Z_WINDOW_WEEKS = 52               # trailing weeks, STRICTLY past (the current report is not in its own window)
Z_MIN_WEEKS = 52                  # need a full window
Z_THRESHOLD = 1.0                 # trade when |z| > 1.0, else flat
SIGNAL_DIRECTION = -1             # CONTRARIAN: position = -sign(z)
HOLD_WEEKS = 1                    # re-evaluated at every release
VOL_WINDOW = 21                   # trailing realised-vol window (days), for equal-risk sizing
RISK_TOTAL = 0.10                 # annual vol budget of the fleet if every currency were active and uncorrelated
N_CURRENCIES = 7
RISK_PER_POSITION = RISK_TOTAL / N_CURRENCIES      # annual vol contributed by each active position
MAX_POSITION = 3.0                # cap on |position| per currency (fraction of NAV)
ANN_DAYS = 252

# ---- RELEASE TIMING (lookahead rule; same class as Bug #2) -----------------------------------
# COT positions are as of TUESDAY and released on FRIDAY 15:30 US Eastern (CFTC's own COT page).
# CFTC's schedule is "tentative", holidays delay a release "by one or two days".  Conservative rule:
#   release = Friday 15:30 America/New_York of the week containing the as-of date;
#   if ANY US federal holiday falls Monday-Friday of that week (or on that Friday), the release is
#   moved to 15:30 ET on the NEXT business day after that Friday (the CFTC schedule delays by 1-2 days;
#   shifting every holiday week is later-or-equal, i.e. cannot create lookahead).
# The legacy files carry NO release timestamp, so the release is derived, not observed.
RELEASE_WEEKDAY = 4               # Friday
RELEASE_HOUR_ET = 15
RELEASE_MINUTE_ET = 30
RELEASE_TZ = "America/New_York"
HOLIDAY_SHIFT = "next business day after the base Friday if any US federal holiday in Mon-Fri of that week"

# Signals for as-of dates inside these windows are EXCLUDED (publication suspended during a US
# government shutdown and later caught up in batches; CFTC's own pages give no catch-up dates, so the
# windows are conservative: they run from the shutdown start to well after the expected catch-up).
#   2013-10-01 .. 2014-01-31   shutdown 2013-10-01..10-16 (end of window is my conservative choice)
#   2018-12-22 .. 2019-03-31   shutdown 2018-12-22..2019-01-25 (end of window is my conservative choice)
#   2025-10-01 .. 2026-01-31   shutdown Oct-Nov 2025; the catch-up end date could NOT be confirmed from
#                              CFTC's pages, so (per the owner's instruction) excluded through 2026-01-31.
SHUTDOWN_EXCLUSIONS = (("2013-10-01", "2014-01-31"),
                       ("2018-12-22", "2019-03-31"),
                       ("2025-10-01", "2026-01-31"))

# ---- ENTRY PRICE ------------------------------------------------------------------------------
# Prices: data/lowfreq/fx_daily.csv = yfinance daily "Close" (X/USD), the Study 9 source (NOT FRED H.10).
# A yfinance daily FX bar is not a fixing: its time of day CANNOT be confirmed, and a bar dated D may
# close at any time up to about D 24:00 London, i.e. before or after 15:30 ET.  Rule (approved):
# the entry price must be the first price fixed STRICTLY AFTER the release timestamp; because the
# fixing time cannot be confirmed, ENTER at the NEXT TRADING DAY's Close (normally Monday): the first
# bar whose calendar date is strictly after the release date (ET).  The test compares the release
# TIMESTAMP with the EARLIEST possible fixing timestamp of the entry bar, taken as 00:00 UTC on the
# bar's date (a bar's Close cannot be fixed before the bar starts).
ENTRY_RULE = "first price bar dated strictly after the release calendar date (ET)"
BAR_EARLIEST_FIXING = "00:00 UTC on the bar date"
PRICE_FILE = os.path.join("data", "lowfreq", "fx_daily.csv")

# ---- costs and financing (same conventions as Study 14 / Study 13a) ---------------------------
COST_PER_SIDE_FX = 2e-4           # 2 bps per side on every |change in position| (Bug #10 assertion reused)
# Financing: the lagged G10 policy-rate differential is both the carry income AND the financing and is
# counted once, as in Study 14; broker mark-up = median G10 swap spread from results/broker_costs.

# ---- SCREEN GATES (generous on purpose; cheap kill test) --------------------------------------
GATE_S1_GROSS_SHARPE = 0.3        # fleet gross Sharpe, full sample
GATE_S2_NET_SHARPE = 0.2          # fleet net Sharpe after costs and financing
GATE_S3_MIN_POSITIVE_SUBPERIODS = 2   # gross Sharpe > 0 in >= 2 of N_SUBPERIODS
N_SUBPERIODS = 3                  # equal thirds by calendar month
GATE_S4_PERCENTILE = 95           # strategy gross Sharpe must beat this percentile of the null
PERM_RUNS = 500
PERM_SEED = 15
# S4 null: per currency keep the SAME number of active weeks (same trade count, 1-week holds); choose
# which weeks at random and give each a random sign; same sizing rule; fleet gross Sharpe.
GATES = ("S1", "S2", "S3", "S4")
GATES_THAT_KILL = ("S1", "S4")    # CLOSING RULE: if S1 or S4 fails the idea is KILLED
NEAR_MISS_FRAC = 0.10

# Report-only (never gates): the opposite (trend-following) sign; per-currency Sharpe; correlation of the
# signal with Study 9 carry and with the ETF trend sleeve; (Dukascopy results: not obtained).

# =============================================================================================

if __name__ == "__main__":
    raise SystemExit("Study 15: implementation not yet added (gates commit)")
