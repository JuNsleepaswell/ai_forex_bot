#!/usr/bin/env python3
"""
study22_intraday_mom.py -- Study 22: intraday momentum in US index CFDs.  ONE SCREEN.

Hypothesis ("who loses"), stated before any result: leveraged ETFs and options market makers must hedge into the US cash
close in the direction of the day's move, regardless of price, so the return from the previous close to 10:00 ET predicts the
15:30-16:00 ET return (Gao, Han, Li & Zhou 2018; Baltussen et al. 2021 link it to gamma hedging).  Who loses: the hedgers.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No signal return has been computed.  What WAS computed before this
commit (Step 0, on the data and the clock mapping only, never on the signal or the trade return):
  * tick-history depth: US500 / US30 ticks from 2017-04-18, USTEC from 2022-07-06; M1/M5 bar history is far too short (M5 from 2025-05);
  * the server clock follows US daylight saving until the 2022 switch and EU daylight saving after it (see SERVER_CLOCK below);
  * mapping validation: correlation of the CFD's mapped 09:30->16:00 ET log return with ^GSPC open-to-close (yfinance), 2,339 usable
    days: all 0.9748, before the switch 0.9753 (n=1276), after 0.9743 (n=1063); required >= 0.95 in both periods (PASSED);
    mapping shifted -1 h: 0.8609 (before 0.8472, after 0.8789); +1 h: 0.8464 (before 0.8440, after 0.8515).
The implementation is added in a LATER commit; tests/test_study22_intraday_mom.py fails if the constants block changes after the gates
commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.
If S1, S4 or S5 fails the idea is KILLED.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any signal or trade return is computed)
# =============================================================================================

# ---- instruments (MetaQuotes-Demo names) -----------------------------------------------------------------------
PRIMARY = "US500"                       # all five gates are evaluated on this instrument alone
SIBLINGS = ("US30", "USTEC")            # REPORT-ONLY (this server's names for DJI30 and NDX100)
DESCRIPTIVE_ONLY = ("USTEC",)           # tick history only from 2022-07-06 (about 4.4 years): never a gate, flagged short-sample
INSTRUMENTS = (PRIMARY,) + SIBLINGS
DATA_SERVER = "MetaQuotes-Demo"

# ---- sample and trading-day calendar --------------------------------------------------------------------------
# Trading days = the dates of ^GSPC daily bars (yfinance, rows with a non-NaN Close), i.e. the NYSE sessions; the file used is committed in
# results/study22/gspc_daily.csv.  A day is in the sample if SAMPLE_START <= date <= SAMPLE_END and the CFD has ticks that day.
SAMPLE_START = "2017-04-18"             # first day with tick history on this server for US500
SAMPLE_END = "2026-12-14"               # last complete ^GSPC day when the data were pulled
CALENDAR_TICKER = "^GSPC"
# Half-days are skipped (cash close 13:00 ET): the Friday after US Thanksgiving; December 24 when it is a Monday-Thursday trading day;
# July 3 when it is a Monday-Thursday trading day.  (No exchange-calendar package is available; the rule is explicit and tested.)
HALF_DAY_RULE = ("friday_after_thanksgiving", "dec24_mon_to_thu", "jul3_mon_to_thu")

# ---- time mapping: US Eastern -> server clock ------------------------------------------------------------------
# Every time below is a US Eastern wall-clock time (America/New_York, so US daylight saving is handled by the tz database).  The server clock
# is UTC+2 in winter and UTC+3 in summer.  SERVER_CLOCK: until SERVER_SWITCH_DATE (inclusive) the summer/winter changeover follows US daylight
# saving (server = Eastern + 7 h); after it, EU daylight saving (last Sunday of March 01:00 UTC to last Sunday of October 01:00 UTC).  The
# exact switch date is not identifiable from the data (the two rules coincide from late March to the end of October each year; the 2022
# evidence: US rule in March 2022, EU rule from the October/November 2022 changeovers), so any date in 2022-03-27 .. 2022-10-30 gives the same mapping.
SERVER_SWITCH_DATE = "2022-06-30"
T_OPEN = "09:30"                        # ET; report-only variant starts here; also the mapping validation
T_PRED = "10:00"                        # ET; the signal return ends here
T_ENTRY = "15:30"                       # ET; trade entry
T_EXIT = "16:00"                        # ET; trade exit; previous day's 16:00 is the previous close
VALIDATION_MIN_CORR = 0.95              # CFD 09:30->16:00 log return vs ^GSPC open-to-close log return, in BOTH periods (passed before this commit)

# ---- prices ---------------------------------------------------------------------------------------------------
# Price at an Eastern time = the BID of the last tick at or before that time (MT5's bar convention).  If that tick is more than MAX_TICK_AGE_S
# seconds old, or none exists, the price is missing and the day is skipped (the number of skipped days per year, by reason, is reported).
# Entry/exit fills use the same tick's bid AND ask (below).  Ticks come from copy_ticks_range with server-clock UTC bounds (Bug #22).
MAX_TICK_AGE_S = 60
PRICE_SIDE = "bid"

# ---- signal and trade -----------------------------------------------------------------------------------------
# r_pred = ln(bid at 10:00 ET / bid at the previous trading day's 16:00 ET).  The previous trading day is the previous ^GSPC date; if its 16:00
# price is missing the day is skipped.  At 15:30 ET go LONG if r_pred > 0, SHORT if r_pred < 0 (r_pred == 0: no trade); exit at 16:00 ET.
# One trade per trading day, unit notional, no stop, no financing (flat before the close).
# Trade return, with the measured spread (a long buys at the ask and sells at the bid; a short sells at the bid and buys at the ask):
#   gross = direction * ln(bid_exit / bid_entry)                         (price move, bid to bid)
#   net   = ln(bid_exit / ask_entry)   for a long;   ln(bid_entry / ask_exit)   for a short
#   cost  = gross - net  (>= 0 up to rounding); no commission (index CFDs carry none at the Study 13a broker; this server's is unknown)
# Daily series = one value per sample day with a trade (skipped days are absent, not zero).  Sharpe = mean / std * sqrt(ANN_DAYS), needs >= 20 days.
ANN_DAYS = 252

# ---- GATES (all on PRIMARY, full sample unless stated) --------------------------------------------------------
GATE_S1_GROSS_SHARPE = 0.5              # gross Sharpe, full sample
GATE_S2_NET_SHARPE = 0.3                # net Sharpe, full sample
# S3 is on GROSS Sharpe on purpose (decided before any result): it asks whether the signal is stable over time, so that the 2017-2020 spread
# regime (round-trip spread about 3-4 bp then, about 1 bp since 2023) does not decide it.  S2 and S5 stay on net.
GATE_S3_MIN_POSITIVE_SUBPERIODS = 2     # gross Sharpe > 0 in >= 2 of N_SUBPERIODS
N_SUBPERIODS = 3                        # equal thirds by calendar month (study15_cot.month_thirds on the sample days)
GATE_S4_PERCENTILE = 95                 # strategy gross Sharpe must exceed this percentile of the null
NULL_DRAWS = 1000
NULL_SEED = 22
# S4 null: SAME days and SAME times and SAME gross return path, direction drawn i.i.d. uniform +-1 per day; gross Sharpe of each of the NULL_DRAWS draws.
GATE_S5_RECENT_NET_SHARPE = 0.0         # net Sharpe > 0 in the LAST of the N_SUBPERIODS sub-periods (recency)
GATES = ("S1", "S2", "S3", "S4", "S5")
GATES_THAT_KILL = ("S1", "S4", "S5")    # CLOSING RULE: if S1, S4 or S5 fails the idea is KILLED; record and stop
GATES_COUNTED_IN_TALLY = len(GATES)     # five gates registered in results/gate_registry.csv, counted even if the idea is killed
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates) ----------------------------------------------------------------------------------
# * per-year skipped days by reason (no_ticks_or_stale, half_day, no_previous_close, zero_signal);
# * direction accuracy (share of trades with gross > 0) with a Wilson 95% interval;
# * the same statistics for US30 and USTEC (USTEC labelled descriptive, short sample);
# * results split by first-half-hour volatility: realised volatility of the 1-minute bid log returns from 09:30 to 10:00 ET, tercile cut points
#   from the full-sample distribution (low / middle / high), gross and net Sharpe and accuracy per tercile;
# * the same trade with the signal = ln(bid at 10:00 / bid at 09:30) only (the 09:30-10:00 return);
# * per year: mean absolute 15:30-16:00 ET return (bp), the measured round-trip cost (median over days of the mean of the entry and exit spreads,
#   in bp of the mid), and the implied break-even accuracy p_be = 0.5 + c / (2 m), c = that year's cost, m = that year's mean absolute return
#   (the hurdle-table definition);
# * the mapping validation (correlation with ^GSPC, by period and shifted +-1 h), recomputed from the committed data.
VOL_BUCKETS = ("low", "middle", "high")
WILSON_Z = 1.96

OUT_DIR = "results/study22"

# =============================================================================================
