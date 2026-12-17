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
