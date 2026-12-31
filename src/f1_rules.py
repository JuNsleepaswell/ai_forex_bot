#!/usr/bin/env python3
"""
f1_rules.py -- FORWARD TEST F1: three frozen candidate strategies run FORWARD on new data with real broker execution on the FusionMarkets-Demo account.

PURPOSE: see whether any of S1 (weekly momentum, Study 33 C3), S2 (month-end flow sign rule, Study 37) or S3 (post-FOMC long USD, a hypothesis taken from the Study 36 placebo) is profitable after REAL costs on
unseen data.  Nothing is tuned.  The rules below are frozen on 2026-12-20 and never change during the test; any later decision goes ONLY in dated AMENDMENTS outside the block.

PRIOR (stated before any forward data): the backtest expectations are zero or negative -- S1 mean net R -0.0052 (764 holdout trades, KILLED), S2 mean net -0.21 bp (535 observations, KILLED), S3 NOT tested
as a trading rule (Study 36 was NOT CONFIRMED; S3 is a post-hoc idea from its placebo).  With about 110 / 60 / 16 trades in 12 months the test can only detect large effects; it is mainly an execution and
cost audit.  "Mean net > 0" is a point-estimate rule, reported WITH its bootstrap p and MDE; only a Holm-adjusted p < 0.05 would be called significant.

STATUS AT FIRST COMMIT: constants only.  No MT5 terminal was queried, no order sent, no price read.  tests/test_f1_rules.py fails if the constants block changes after the gates commit.
"""
import hashlib
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-20; committed BEFORE any order or any forward price)
# =============================================================================================
STUDY = "Forward test F1"
FROZEN_DATE = "2026-12-20"

# ---- ACCOUNT AND GUARD ---------------------------------------------------------------------------------------------------------------------------------------------------------------
# DEMO ONLY for the whole 12 months (min lot makes 1% risk impossible at RM166 per strategy).  REAL-MONEY PHASE NOT PART OF F1; reassess after 12 months.
# The guard refuses ANY account whose trade mode is not DEMO (MT5 ACCOUNT_TRADE_MODE_DEMO = 0), refuses a server other than SERVER, has no bypass flag and no environment override, and never reads, prints
# or logs the login number.  The explicit confirm flag of live_guard (--i-understand-this-trades) is kept as a confirmation, not a bypass.
SERVER = "FusionMarkets-Demo"
ACCOUNT_KIND_REQUIRED = "DEMO"
# Terminal calls allowed for F1 (the standing "no live terminal queries" rule is lifted for F1 ONLY, 2026-12-20): read D1 bars, symbol info, ticks, positions, orders and deal history of the F1 magic numbers,
# order_check, and -- only after the user approves the final frozen block -- demo orders.  Nothing else.
DRY_RUN_WEEKS = 2              # first phase: order_check only, NO orders; the 12 months start only after the user decides

# ---- VIRTUAL ALLOCATION AND UNITS ------------------------------------------------------------------------------------------------------------------------------------------------------
ALLOC_TOTAL_MYR = 500
ALLOC_PER_STRATEGY_MYR = 166
RISK_FRAC = 0.01               # 1% of a strategy's allocation per trade, ACCOUNTING ONLY (the demo trades LOTS)
LOTS = 0.01                    # fixed minimum lot for every trade of every strategy
# UNITS.  S1: R = net P&L in price / sd (sd = SL_ATR_MULT x ATR14 of the signal bar) with real broker stops; % of allocation = R x RISK_FRAC.  S2 and S3: net basis points of NOTIONAL, 1e4 x (profit +
# commission + swap, from the broker deals, in USD) / notional in USD (lots x 100,000 x price for EURUSD GBPUSD AUDUSD; lots x 100,000 for USDJPY USDCAD), pooled over pairs as in Studies 36/37.  HYPOTHETICAL
# R for S2/S3 is REPORT-ONLY: S2 1R = S2_R_BP bp of notional; S3 1R = SL_ATR_MULT x ATR14(D1) of the signal bar (no stop is ever sent for S2/S3).
S2_R_BP = 10.0
VIRTUAL_NOTIONAL_FRAC = 1.0    # S2/S3 virtual notional = allocation x this (leverage 1), used only to express bp drawdown as % of allocation

# ---- S1 WEEKLY MOMENTUM (Study 33 C3, frozen exactly) -----------------------------------------------------------------------------------------------------------------------------
S1_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD")
ATR_BARS = 14                  # simple mean of the true range over the last 14 COMPLETED D1 bars, TR = max(H-L, |H-C[-1]|, |L-C[-1]|)
MOMENTUM_WEEKS = 12
SL_ATR_MULT = 1.5
TP_R_MULT = 2.0
MAX_HOLD_BARS = 20
COST_BUDGET_FRAC = 0.05
# SIGNAL.  On the last COMPLETED D1 bar of each week (the bar after which the next bar belongs to a different ISO week), direction = sign(close[t] / close[w-12] - 1), w-12 = the week-end bar 12 entries earlier in
# the list of week-end bars; a zero return = no signal.  ENTRY = a MARKET order at the open of the next D1 bar (the first minute of the new bar), only if the pair has no open position or pending order of the
# S1 magic number (one position per pair).  SL = entry quote -/+ sd and TP = entry quote +/- TP_R_MULT x sd, both sent with the order (broker side), sd = SL_ATR_MULT x ATR14[t].  TIME EXIT: the position is
# closed at market in the last minutes of the MAX_HOLD_BARS-th D1 bar counting the entry bar as the 1st (the study closes at that bar's close).  COST BUDGET (Study 33, same constants): reject the signal if
# (RT_COST_POINTS x POINT_SIZE + commission price) > COST_BUDGET_FRAC x sd; a rejection is logged, no order is sent.
RT_COST_POINTS = {"EURUSD": 6.00, "GBPUSD": 6.87, "USDJPY": 9.29, "AUDUSD": 6.72, "USDCAD": 10.66}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3, "AUDUSD": 1e-5, "USDCAD": 1e-5}
COMMISSION_USD_PER_LOT_RT = 4.00
LOT_UNITS = 100_000.0
QUOTE_NOT_USD = ("USDJPY", "USDCAD")
BACKTEST_S1 = "results/study33/gates.json (C3 holdout mean net R -0.0052, 764 trades, KILLED)"

# ---- S2 MONTH-END FLOW (Study 37 sign rule, ALL 5 pairs) -------------------------------------------------------------------------------------------------------------------------
S2_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD")
S2_PAIR_SIGN = {"EURUSD": +1, "GBPUSD": +1, "AUDUSD": +1, "USDJPY": -1, "USDCAD": -1}   # +1: long the pair = long the foreign currency; -1: long the pair = short the foreign currency
S2_FOREIGN_PROXY = {"EURUSD": "EZU", "GBPUSD": "EWU", "USDJPY": "EWJ", "AUDUSD": "EWA", "USDCAD": "EWC"}
S2_US_PROXY = "SPY"
# EVENT DAY t = the last SPY trading day of the month = the last weekday of the month that is not in NYSE_CLOSED_MONTH_END (hand-listed NYSE full closures that fall on a month's last weekday in 2026-12 .. 2028-01;
# ASSUMPTION: the NYSE is OPEN on Friday 2027-12-31 although 2028-01-01 is a Saturday).  Checked AFTER the fact against the SPY bars: a mismatch is logged as DISCREPANCY and reported, the rule is not changed.
NYSE_CLOSED_MONTH_END = ("2027-05-31",)
# SIGNAL (Study 37, the Tiingo adjusted closes of SPY and the foreign ETF): p = the last SPY date of the PREVIOUS month, tm1 = the SPY date before t; r_US = SPY[tm1]/SPY[p]-1, r_ETF = ETF[tm1]/ETF[p]-1,
# r_FX = return of the FOREIGN currency against the USD between the broker D1 closes dated p and tm1 (latest bar dated <= the day, at most 3 days older; none = no trade), r_local = (1+r_ETF)/(1+r_FX)-1,
# x = 100 x (r_local - r_US).  x < 0 -> LONG the foreign currency vs USD; x > 0 -> SHORT it; x == 0 -> no trade.  Direction of the PAIR = (+1 long / -1 short) x S2_PAIR_SIGN.
# TRADE: market order at 15:00:00 London (server 17:00:00), closed at market at 16:00:00 London, no stop, no target.  London time = server time minus 2 hours (Study 27 'always_eu').
S2_ENTRY_LONDON = "15:00"
S2_EXIT_LONDON = "16:00"
LONDON_MINUS_SERVER_H = -2
S2_SIGNAL_START_LONDON = "14:45"   # the job starts here, computes and LOGS the signals, then waits for 15:00:00
BACKTEST_S2 = "results/study37/gates.json (mean net -0.21 bp per pair-trade, 535 observations, KILLED; pooled slope -0.611 bp per pp)"

# ---- S3 POST-FOMC USD (new data only) -----------------------------------------------------------------------------------------------------------------------------------------------
# After each SCHEDULED FOMC decision (the second day of the meeting, official Fed calendar), LONG USD: SHORT EURUSD and LONG USDJPY.  ENTRY = a market order at the open of the first D1 bar whose date is strictly
# AFTER the decision date (Study 36 rule); EXIT = a market order at the open of the 5th D1 bar after the entry bar.  No stop.  Unscheduled meetings are NOT traded.  Hypothesis taken from the Study 36 placebo
# (always-long-USD around FOMC dates); Study 36 itself was NOT CONFIRMED, so this is tested ONLY on data after 2026-12-20.
S3_PAIR_DIRECTION = {"EURUSD": -1, "USDJPY": +1}
S3_HOLD_BARS = 5
# Source: Federal Reserve Board, FOMC Meeting calendars and information (federalreserve.gov/monetarypolicy/fomccalendars.htm), page 'Last Update: December 09, 2026', fetched 2026-12-20; the page states
# each meeting date is tentative until confirmed at the meeting before it (a change is recorded as a dated amendment).  Decision date = the second day of the meeting; 2028-01-26 from the same page's note.
FOMC_DECISION_DATES = ("2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17", "2028-01-26")
BACKTEST_S3 = "results/study36/gates.json (5d horizon; not a tested rule of this form)"

# ---- EXECUTION -----------------------------------------------------------------------------------------------------------------------------------------------------------------------
MAGIC = {"S1": 370101, "S2": 370102, "S3": 370103}
DEVIATION_POINTS = 50
# NO RETRY: a market order is sent ONCE.  A definite rejection is logged (REJECTED) and the trade is skipped.  A timeout, no result or an unknown retcode goes through order_state.reconcile_order and, if the
# outcome is still unknown, the job STOPS and reports (never resends).  A partial fill is kept as filled and never topped up.
# MISSED JOBS: S1/S3 entries (the daily job) more than MISSED_MIN_DAILY minutes after the new bar's open, and the S2 entry more than MISSED_MIN_S2 minutes after 15:00:00 London, are logged MISSED and NOT
# traded (a skipped trade is an execution outcome and is reported).  EXITS are never skipped: a late exit is executed at once and flagged LATE_EXIT.
MISSED_MIN_DAILY = 60
MISSED_MIN_S2 = 2
# DAILY JOB = one process per server midnight: phase A (from server 23:50) closes S1 positions on their MAX_HOLD_BARS-th bar; then it waits for the new bar and phase B (server 00:00:20 onward) exits S3
# positions on their 5th bar after the entry bar, then logs and enters S1 signals (Mondays only: the new bar is the first of an ISO week) and S3 entries.  Idempotent: a signal key already in the log is skipped.

# ---- PRE-COMMITMENT LOG ---------------------------------------------------------------------------------------------------------------------------------------------------------------
# forward_f1/signals.jsonl: append-only JSON lines {seq, ts_utc, kind, payload, rules_sha, git_head, prev, hash}; hash = sha256 of the canonical JSON of the line without 'hash'; prev = the previous line's hash
# (genesis 'GENESIS').  A signal line is written and flushed (fsync) BEFORE its order is sent; the order path refuses to send without it.  No account data is ever written to this file (it is committed).
# forward_f1/private/fills.jsonl (gitignored, same chain): fills, spreads, commission, swap, retcodes.  Only its last hash is committed.  rules_sha = sha256 of this constants block.
LOG_HASH = "sha256"
LOG_GENESIS = "GENESIS"

# ---- EXIT RULES (per strategy, whichever comes first) ---------------------------------------------------------------------------------------------------------------------------
# (a) DRAWDOWN: peak-to-trough of the cumulative net result of CLOSED trades reaches DD_STOP_FRAC of the allocation: S1 = 30R (R x RISK_FRAC); S2/S3 = 3000 bp of virtual notional (VIRTUAL_NOTIONAL_FRAC = 1;
#     effectively unreachable, disclosed).  (b) NET NEGATIVE AT 50: checked ONCE, when the 50th closed trade of the strategy closes: cumulative net < 0 stops it.  (c) TIME: MAX_TEST_MONTHS months after the
# recorded START entry of the log.  After any stop the strategy sends NO more orders but its signals keep being logged flagged SHADOW (scored at the final evaluation with the studies' simulators, report-only).
DD_STOP_FRAC = 0.30
NET_NEG_AFTER_TRADES = 50
MAX_TEST_MONTHS = 12

# ---- FINAL EVALUATION (12 months, or at a stop; per strategy; registry rows F1-S1, F1-S2, F1-S3) ---------------------------------------------------------------------------------
# Statistic: S1 mean net R per closed trade; S2/S3 mean net bp per closed trade.  GATE: mean net > 0.  Reported honestly with: a one-sided recentred bootstrap p (10,000 draws, seed BOOT_SEED, blocks = calendar
# month of entry for S1 and S2, FOMC event for S3), Holm across the 3 strategies, the bootstrap MDE (80% power, 5% one-sided: (1.645 + 0.842) x bootstrap SE), costs paid, drawdown, the backtest expectation
# beside it, and the shadow trades separately.  LABELS: POSITIVE_SIGNIFICANT = mean > 0 and Holm p < ALPHA; POSITIVE_NOT_DISTINGUISHABLE = mean > 0, Holm p >= ALPHA; NEGATIVE = mean <= 0; NO_TRADES = none.
# The 50-trade and drawdown stops are optional stopping: a stopped strategy's p is valid only for the as-stopped sample and is labelled so.
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 20261220
MDE_Z = 1.645 + 0.842
GATES = ("F1-S1", "F1-S2", "F1-S3")
GATES_COUNTED_IN_TALLY = 3
MONTHLY_REPORT = "forward_f1/reports/YYYY-MM.md, generated from the two logs only (no hand-entered numbers)"
# =============================================================================================
# IMPLEMENTATION (added after the gates commit)
# =============================================================================================
_KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
_END = "# IMPLEMENTATION (added after"


def constants_block_text(path: str | None = None) -> str:
    """The frozen block exactly as in the file (line endings normalised, stripped)."""
    s = open(path or os.path.abspath(__file__), encoding="utf-8").read().replace("\r\n", "\n")
    return s[s.index(_KEY):s.rindex("# ====", 0, s.index(_END))].strip()


def rules_sha(path: str | None = None) -> str:
    return hashlib.sha256(constants_block_text(path).encode("utf-8")).hexdigest()


# =============================================================================================
# AMENDMENT 1 CONSTANTS  (dated 2026-12-21; PRE-START; outside the frozen block above, which is NOT edited)
# =============================================================================================
# WHAT: S1 and S3 ENTRIES move from the D1 open (the daily job entered at server 00:00:20 + polling) to the open of the first H1 bar after the daily rollover = server 01:00:00 (07:00 MYT in UK winter, 06:00
# MYT in UK summer).  Order time = A1_ENTRY_SERVER_HOUR:00:A1_ENTRY_DELAY_S server time.  Everything else is unchanged: the signal (last completed week-end D1 bar, or the first D1 bar after an FOMC decision
# date), SL/TP distances (sd and TP_R_MULT x sd from the quote at order time), the cost budget, the time-exit counting (S1: MAX_HOLD_BARS-th D1 bar counting the entry D1 bar as the 1st, closed in its last
# minutes; S3: open of the 5th D1 bar after the entry D1 bar, still at the D1 open), one position per pair, no retry.  S2 is untouched.
# MISSED rule for these entries: the entry is MISSED (logged, not traded) if the job reaches it more than A1_ENTRY_MISSED_MIN minutes after server 01:00:00 (MISSED_MIN_DAILY is read from that time, not from 00:00).
# WHY (execution cost observed in the dry run; NO trade, outcome or P&L has been seen -- no order has ever been sent): the 2026-12-21 dry run (order checks only) entered at server 00:02, inside the daily rollover
# spread spike: first-tick spreads USDCAD 108 points and GBPUSD 181 points (first GBPUSD tick only at 00:05:00, which also made the job skip GBPUSD silently: a logging bug fixed separately) against 6 to 10 points on EURUSD,
# USDJPY and AUDUSD.  A fixed later, pre-declared entry minute avoids paying the spike.  Not tuned: one fixed clock time, chosen before any entry was made, never changed again.
# NOT CHANGED, DISCLOSED: S3 EXITS stay at the D1 open (server 00:00:20), i.e. inside the same spike; S1 time exits stay at 23:55 (before rollover).  Spreads are logged at every order check and fill to compare.
A1_DATE = "2026-12-21"
A1_ENTRY_SERVER_HOUR = 1
A1_ENTRY_DELAY_S = 20
A1_ENTRY_MISSED_MIN = 60
# =============================================================================================
# END AMENDMENT 1
# =============================================================================================
_A1_KEY = "# AMENDMENT 1 CONSTANTS"
_A1_END = "# END AMENDMENT 1"


def amendment1_text(path: str | None = None) -> str:
    s = open(path or os.path.abspath(__file__), encoding="utf-8").read().replace("\r\n", "\n")
    return s[s.index(_A1_KEY):s.index(_A1_END)].strip()


def amendment1_sha(path: str | None = None) -> str:
    return hashlib.sha256(amendment1_text(path).encode("utf-8")).hexdigest()


# =============================================================================================
# AMENDMENT 2 CONSTANTS  (dated 2026-12-21; PRE-START; outside the frozen block, which is NOT edited; Amendment 1 is not edited either)
# =============================================================================================
# WHAT: S3 EXITS move from the D1 open (server 00:00:20) to server A2_S3_EXIT_SERVER_HOUR:00:A2_S3_EXIT_DELAY_S = 01:00:20 on the SAME exit day.  Counting is unchanged: the exit day is the 5th D1 bar after the
# entry D1 bar (S3_HOLD_BARS); an S3 position that is overdue (the exit day passed) is closed at 01:00:20 of the next job day and flagged LATE_EXIT; an exit is never skipped.  S3 entries stay at 01:00:20 (Amendment 1).
# S1 time exits stay at 23:55 of the 20th bar (before rollover).  S2 is untouched.
# WHY (rollover execution cost seen in the dry run; NO order, outcome or P&L has been seen): the 2026-12-21 dry run found first-tick spreads of 108 points (USDCAD) and 181 points (GBPUSD, first tick 00:05:00) around
# the server 00:00-00:05 rollover against 6 to 10 on the other pairs; Amendment 1 moved the entries out of that window and the S3 exit at 00:00:20 sits in the same window.  Not tuned: one fixed clock time chosen before any order.
A2_DATE = "2026-12-21"
A2_S3_EXIT_SERVER_HOUR = 1
A2_S3_EXIT_DELAY_S = 20
# =============================================================================================
# END AMENDMENT 2
# =============================================================================================
_A2_KEY = "# AMENDMENT 2 CONSTANTS"
_A2_END = "# END AMENDMENT 2"


def amendment2_text(path: str | None = None) -> str:
    s = open(path or os.path.abspath(__file__), encoding="utf-8").read().replace("\r\n", "\n")
    return s[s.index(_A2_KEY):s.index(_A2_END)].strip()


def amendment2_sha(path: str | None = None) -> str:
    return hashlib.sha256(amendment2_text(path).encode("utf-8")).hexdigest()


AMENDMENTS = ["2026-12-21 (pre-START) A1: S1/S3 entries at server 01:00:20 (first H1 bar after rollover) instead of the D1 open; see the AMENDMENT 1 block",
              "2026-12-21 (pre-START) A2: S3 exits at server 01:00:20 of the same exit day instead of the D1 open; see the AMENDMENT 2 block"]     # dated post-freeze decisions ONLY
NOTES = ["2026-12-31 FROZEN DECISION RULE FOR THE ENTRY TIME (written BEFORE any 60-second-window sample of 4-8 Jan 2027 exists or has been read; pre-START; no rule, pin, schedule or entry-time change by this note itself; the decision it describes is made once, on Friday 2027-01-08).  CANDIDATES (server clock, sample at hh:mm:20): 00:10:20, 00:30:20, 01:00:20 (the current entry time, Amendment 1) and 02:00:20.  DATA: SPREAD_SAMPLE records that carry a 60-second window (field win_n present; legacy last-tick samples are not used) with labels SPREAD_H00M10, SPREAD_H00M30, SPREAD_H01 (ENTRY_01_00 is the same instant and is its alias) and SPREAD_H02, for the five pairs, on the server dates Monday 2027-01-04 to Friday 2027-01-08 only.  CLEAN DAY: a non-holiday server weekday on which all 4 candidates x 5 pairs have a valid sample (not MARKET_CLOSED, win_n > 0); only clean days enter.  The target is 5 clean days; with 3 or 4 the rule is applied and the day count is stated next to the result; with fewer than 3 there is NO decision (the user is told, nothing is changed).  CELL: per candidate and pair, the mean over the clean days of the daily window mean, median and 90th percentile spread, in broker points (the cells of the spread table).  A candidate QUALIFIES iff for EVERY one of the five pairs cell median <= 2 x the pair's Study 13a median and cell p90 <= 4 x that median (13a medians in points, f1_jobs.MEDIANS_13A: EURUSD 1.00, GBPUSD 1.87, USDJPY 1.33, AUDUSD 1.72, USDCAD 3.72).  DECISION: the EARLIEST qualifying candidate.  If NONE qualifies: the candidate with the lowest SUM over the five pairs of the cell MEAN spread in R (cell mean in points x point size / 1R price, 1R = 1.5 x ATR14 of D1 as one_r_points, the same 1R as the table's % of 1R); an exact tie goes to the earlier candidate.  If the chosen candidate is not 01:00:20 the change is made as AMENDMENT 3 with its own block and a new pin, BEFORE START and only with the user's approval of that block (this rule only names the candidate; whether S3 exits move with the entries is stated in Amendment 3).  02:00:20 is sampled with a 60-second window every weekday by F1_SpreadSample (SPREAD_HOURS includes 2); a test asserts it.  Implemented as f1_report.decide_entry_time (report-only, printed under the spread table; it never edits a rule), tested on synthetic samples only",
         "2027-01-01 MODEL REFINEMENT, SHORT STOPS (modelled P&L of dry-run and shadow positions only; no order, no rule, no pin, no live stop changed): a SHORT is stopped by an ask-side order, but the H1 / M1 bars are bids, so for SHORT positions (S1, S1C, X) the modelled stop triggers when bar high + spread_est >= stop and fills at max(stop, bar open + spread_est) -- in ask terms the stop itself when there is no gap, the open ask when the bar gaps through it (the first version of 2027-01-01, commit 89d690f, filled at max(stop, open) + spread_est, which double-counted the spread when there was no gap; corrected the same day) -- with spread_est = the median 60-second-window spread (points) of the SPREAD_SAMPLE records of that symbol at that server hour (market closed, holiday and no-tick samples excluded), else the Study 13a median; the DRYRUN_EXIT records the estimate and its source (stop_spread_est_points, stop_spread_est_source).  Longs, and the targets of shorts, are unchanged (bid bars).  Samples exist only at the sampled hours (00-04 server and the X times), so most hours use the 13a fallback.  DRYRUN_EXIT records written before this change are not recomputed",
         "2026-12-31 DRY-RUN EXITS, SHADOW X2 / X3 AND X SPREAD SAMPLES (logging only; no order, no rule, no pin, no entry or exit time of S1-S3 changed; no START).  (1) DRYRUN_EXIT: every dry-run position (the order_check of S1, S2, S3, logged as DRYRUN_CHECK) and every shadow position (SHADOW_ENTRY: S1C, X2, X3 and the shadow signals of a stopped strategy) is closed in the private log at its rule's exit time -- S1 and S1C at the 20th D1 bar (the 23:55 check), S2 at 16:00 London, S3 at 01:00:20 on the 5th bar (Amendment 2), X at its own exit time -- by a DRYRUN_EXIT record: the exit quote (bid for a long, ask for a short), the 60 s window of ticks at the exit (n, mean, median, p90, share > 0), the entry window, and the MODELLED P&L in points, R, bp and pips.  MODEL: entry at the logged quote (so the spread is paid at both ends); commission = $4 per lot round trip as a price (x the entry price for USDJPY / USDCAD); swap = the broker swap of the side (points, swap mode 1) x the rollovers crossed (Monday-Thursday 1 each, the triple-swap day 3, Friday-Sunday 0); S1 and S1C stop / target (1 sd / 2 sd) checked on H1 bar highs and lows, X stops on M1 bars, from the entry bar on (bar prices are bids, the entry bar's first seconds are included, a stop and a target in one bar = the stop, the stop fills at the worse of the level and the bar open, no slippage); 1R = sd (S1, S1C), 10 bp of the entry price (S2), 1.5 x ATR14 of the last completed D1 bar (S3, report-only), the stop distance (X).  An exit is never skipped: a stale tick (market closed) keeps the position open until a run with a fresh tick (flagged LATE_EXIT); an X position whose exit is more than 30 minutes late is VOID (no P&L).  The 60 s window at the ENTRY is logged directly in every DRYRUN_CHECK and SHADOW_ENTRY.  In live mode only the shadows are modelled (the real S1-S3 fills are in FILL / CLOSED).  The monthly report scores them in a MODELLED, report-only table (no gate, no verdict).  Dry-run checks written before this change (for example the S2 checks of 2026-12-31) carry no entry snapshot and are not modelled.  (2) SHADOW X2 AND X3 (command shadowx, task F1_ShadowX, always the dry-run logs, no order path at all): X2 = the Study 38 A1 / A2 rules on USDJPY (A1 long 23:00 UTC on the day before D to 00:55 UTC on D with a 25-pip stop; A2 short 00:55:30 to 01:30 UTC with a 12-pip stop; D = every Tokyo business day, gotobi days as X2 trades and all other Tokyo business days as PLACEBO trades, groups X2-A1-G / X2-A1-P / X2-A2-G / X2-A2-P), X3 = the Study 38 B rules on EURUSD (short 07:00 -> 13:00 London, long 13:00 -> 20:45 London, 60-pip stop each, every London business day outside 24 Dec - 2 Jan; groups X3-B_short-L, X3-B_long-L), taken from the frozen block of src/study38_flow.py at the gates commit cce1836; the Tokyo and London calendars are src/study38_calendar.py ported to src/f1_cal.py (holidays==0.111 pinned in requirements.txt).  Each trade is a SHADOW_SIGNAL (signal log, tag SHADOW_X2 / SHADOW_X3) before its SHADOW_ENTRY; Tokyo / London holidays write a NO_SIGNAL (reason) and no sample; a target reached more than a minute late is MISSED.  DIFFERENCE FROM THE BACKTEST, stated: the study used the nearest bar on its data grid (A1 exit 01:00 UTC instead of 00:55, A2 entry 01:00 instead of 00:55:30, B-long exit 21:00 London instead of 20:45); the shadow trades at the published times (+ 2 s of job latency), so its results are an exact-time version, not a replication of the backtest rows.  NO X4.  (3) SPREAD SAMPLES at the X rule times: 60 s window SPREAD_SAMPLE records labelled SPREAD_X_UTC2300, SPREAD_X_UTC0055, SPREAD_X_UTC0130 (USDJPY) and SPREAD_X_LON0700, SPREAD_X_LON1300, SPREAD_X_LON2045 (EURUSD) on the business days of the rules, tabled in spread_table.md.  The task F1_ShadowX has 9 weekly triggers (local MYT, UTC+8): Mon-Fri 06:58, 08:53, 09:28 (the UTC events), Mon-Fri 13:57 / 14:57, 19:57 / 20:57 (London 07:00 and 13:00 in summer / winter) and Tue-Sat 03:42 / 04:42 (London 20:45); each trigger waits at most 10 minutes for its target and is idempotent.  (4) The frozen 8 Jan entry-time decision (the first note above) is implemented as f1_report.decide_entry_time and printed under the spread table; 02:00:20 is sampled every weekday with a 60 s window (test); the table labels now say current / candidate",
         "2026-12-31 SHADOW VARIANT S1C (logging only, report-only; no order, not a gated strategy, no change to S1, S2, S3, the frozen block, the amendments or any pin): S1C = the S1 signals whose direction has a POSITIVE broker swap at the entry check (swap_long > 0 for a long, swap_short > 0 for a short, the terminal-reported Fusion value at 01:00:20 server, in the units of swap_mode; a missing, zero or negative swap = not S1C).  The entry job writes each S1C as a SHADOW_SIGNAL (the kind that is never traded; the closest existing record to a SIGNAL that cannot reach the order path) with strategy S1C, tag SHADOW_S1C, its own key S1C-<pair>-<signal date>, the S1 key, and the swap_long / swap_short / swap_mode of that moment; it is written even if S1 itself is MISSED, ignored, cost-rejected or shadowed, and is idempotent.  Separately the entry job logs a SWAP_SAMPLE (private log) with the broker swap long / short / mode / triple-swap day of ALL five pairs at every entry check, once per server date, whether or not a signal is due.  The monthly report has a REPORT-ONLY S1C section (S1 signals vs S1C signals, their swaps, the median broker swap per pair).  ORIGIN: S1C comes from a post-hoc analysis of the backtest trades (the swap column of Study 33 C3), so the backtest CANNOT judge it: any apparent edge there was selected after seeing the result.  Only these forward records can, and only descriptively: shadow-outcome scoring is not implemented, no gate or verdict applies, and the S1 results, exit rules and Holm family are unchanged.  Demo swaps may differ from live ones",
         "2026-12-31 CORRECTION to the spread measurement of the note below (reporting only; no rule, pin, schedule or entry-time change): the account is a raw-spread account, so ask == bid (spread 0) is a REAL zero spread (the cost is the commission) and is VALID, not invalid.  INVALID is only: ask < bid (such ticks are left out and counted), no ticks in the 60-second window, or MARKET_CLOSED.  For each 60-second window ending at the sample time the sample stores the tick count, the MEAN spread over all ticks (the expected cost of a market order), the median, the 90th percentile and the share of ticks with spread > 0; the median over the positive ticks is kept REPORT-ONLY for comparison.  Older samples (last tick only) are recomputed as a window of one tick (a 0 counts as 0) and flagged legacy in the tables.  The tables show mean, median and p90 per pair and hour in points and as % of 1R, averaged over the clean days.  The candidate times 00:10:20 and 00:30:20 keep being sampled every weekday (no end date in the code); they are reported after Friday 2027-01-08, when they have 5 clean weekdays (4-8 Jan); no entry-time amendment is decided before then.  DEMO SPREADS MAY DIFFER FROM LIVE: these are quotes of the FusionMarkets-Demo feed, whose spread and tick behaviour need not match a live account (ask == bid on most demo ticks, broker symbol spread 0), so a live commission and live spreads must be checked before any cost conclusion",
         "2026-12-31 logging, reporting and housekeeping (no rule change, no pin change, no entry or exit time changed): (1) SPREAD MEASUREMENT.  The demo feed delivers ask == bid (spread 0) on most ticks outside the rollover window and the broker symbol spread reads 0, so the last-tick spread is often 0 and is NOT a spread.  Every SPREAD_SAMPLE now also records bid, ask, tick flags, tick time in ms, the broker symbol spread, tick_valid (ask > bid) and the 60 seconds of ticks ending at the sample time (copy_ticks_range): win_n, win_n_valid, win_median_all (zeros included) and win_median_valid (valid ticks only).  A spread of 0 / ask == bid is INVALID; the tables use win_median_valid (older samples: the last-tick spread) and EXCLUDE invalid samples; the spreadtable command also reports how often the sources disagree.  The USDCAD 0 / 123 of 2026-12-29 were two DIFFERENT ticks 4 s apart (the 123 tick at 01:00:17, the zero-spread tick at 01:00:21) because the entry job took its sample at 01:00:22.3 (about 2 s after its target) while the spread job sampled at 01:00:20.08: wide ticks are brief and the last tick is a noisy measure.  (2) CANDIDATE SAMPLE TIMES 00:10:20 and 00:30:20 server (labels SPREAD_H00M10, SPREAD_H00M30) are logged by the F1_SpreadSample run that starts at 23:57 server (it chains 00:00:20 -> 00:10:20 -> 00:30:20 in one process, SPREAD_CHAIN_MAX_S = 1500); they are tabled but do not enter the clean-weekday definition; NO entry time is changed.  (3) The F1_S2 task context sees TIINGO_API_KEY (one-off task KEY_PRESENT yes, same principal and settings, removed afterwards).  (4) WEEKLY COMMIT automated: task F1_WeeklyCommit (Mondays 10:30 MYT, src/f1_weekly.py) commits ONLY forward_f1/dryrun/signals.jsonl and forward_f1/reports/spread_table.md (market data and RUN records, no account data, no trailer) and pushes; a broken chain or a failed push is written to the faults file.  forward_f1/reports/ is gitignored EXCEPT spread_table.md, because the monthly reports will hold live trade results; the first Monday commit was missed on 2026-12-28 and made by hand on 2026-12-31",
         "2026-12-24 logging and exit safety (no rule change, no pin change): (1) every SPREAD_SAMPLE stores tick_age_s and market_closed (no tick, or the last tick older than 10 minutes on the server clock); closed samples and the HOLIDAY server dates 2026-12-24, 2026-12-25, 2026-12-31 and 2027-01-01 are excluded from the medians automatically (f1_report.spread_medians, command spreadtable); a run whose samples are all stale writes RUN detail MARKET_CLOSED; (2) a close (S1 or S3 time exit) that meets a stale tick (> 10 minutes) or a market-closed retcode (10018, 10021) is DEFERRED (CLOSE_DEFERRED record, no stop) and executed at the next run with a fresh tick, flagged LATE_EXIT; every other rejection still stops and reports.  Entries are unchanged: a closed-market entry rejection is still treated as ambiguous and stops",
         "2026-12-23 BUG (found in the dry run, fixed; no rule change): F1_Entry and F1_SpreadSample both appended to the private dry-run log at server 01:00:20 and interleaved their writes (forked hash chain, duplicate seq numbers and a stray line), so every later job crashed on reading it (task result 1) and the 02:00:20-04:00:20 samples of 23 Dec were lost.  Fix: every read and append of a shared log or faults file now takes a cross-process file lock (<file>.lock; gitignored); every job verifies the hash chain of each log it uses BEFORE connecting to MT5 and, if a log is bad, writes a LOG_FAULT record (job, time, which log, first bad line) to forward_f1/faults.jsonl, sends no orders and exits 0; the report lists the faults.  The corrupted private dry-run log was NOT repaired: it was renamed to a dated .corrupt copy (local only) and a fresh chain started",
         "2026-12-22 logging only (no rule change, dry run only): new task F1_SpreadSample (command spreads) writes SPREAD_SAMPLE (labels SPREAD_H00..SPREAD_H04) for all 5 pairs at server 00:00:20, 01:00:20, 02:00:20, 03:00:20 and 04:00:20 on every server weekday, from read-only ticks; no orders, no signals, always the dry-run logs; no entry or exit time is changed.  After 5 weekdays the median spread per pair and hour is tabled against the Study 13a medians and against 1R = 1.5 x ATR14, and the user decides on any amendment from that table before START",
         "2026-12-21 housekeeping (no rule): forward_f1/dryrun/signals.jsonl is TRACKED and changes on every dry-run run; no job guard looks at it (check_frozen compares hashes only; the log head label looks at git status of src/f1_rules.py alone, so a dirty dry-run log is harmless).  Decision: it is COMMITTED ONCE A WEEK (Mondays, with the counts), not gitignored, so the hash-chained dry-run record is backed up on origin; it holds no account data (private/ is gitignored)",
         "2026-12-21 logging only (dry run): the entry job writes a SPREAD_SAMPLE (label ENTRY_01_00) with spread_points of all 5 pairs at 01:00:20 server on every run that waits for or reaches 01:00, even if no entry is due; not written when orders are live",
         "2026-12-21 logging only (dry run): at each 23:55 S1 exit check a SPREAD_SAMPLE record holds spread_points of all 5 pairs, with or without a position",
         "2026-12-21 logging only (no rule): every daily/entry/s2 run writes a RUN record (job, trigger time, NOT_YET / ACTED / MISSED / STALLED / STOPPED); every pair evaluated writes SIGNAL or NO_SIGNAL with a reason",
         "2026-12-21 BUG (found in the dry run, fixed): the daily job polled only EURUSD for the new D1 bar and silently skipped any pair whose own bar did not exist yet (GBPUSD: first tick 00:05:00, job ran 00:02:05); no record was written"]
