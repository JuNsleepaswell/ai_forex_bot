#!/usr/bin/env python3
"""
study21_engine_xcheck.py -- Study 21: independent engine cross-check of Study 17.

Question, stated before any result: does an independent engine -- an MQL5 Expert Advisor run in the MT5
Strategy Tester ("every tick based on real ticks", real variable spread) -- reproduce the trades of the Python
Study 17 backtest when it is given EXACTLY Study 17's rules?  This is a VERIFICATION, not a strategy study:
no gate here says anything about profitability, and Study 17's KILLED verdict is not re-opened by it.

The port changes NOTHING about Study 17's rules: three patterns (bull/bear engulfing, pin bar, inside bar), the
D1 50-SMA trend filter (last completed D1 close vs its SMA), entry at the open of the bar after the pattern bar,
exit at the close of the 4th bar held, no stop/target, overlapping signals stack.  EURUSD and USDJPY only.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the decision procedure ONLY.  No EA has been run, no
Python trade list for this comparison has been produced.  The implementation (comparator, report) and the .mq5
source are added in LATER commits; tests/test_study21_engine_xcheck.py fails if the constants block changes after
the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any tester run or comparison)
# =============================================================================================

STUDY_ID = "Study 21"
INSTRUMENTS = ("EURUSD", "USDJPY")           # EURUSD and USDJPY only
N_INSTRUMENTS = 2

# ---- the Python reference run ------------------------------------------------------------------
# Reference = src/study17_candlestick.py UNCHANGED (patterns, consec_from, d1_features/asof_d1, build_trades) on the
# SAME data files Study 17 used (data/study17_demo/{ticker}_H1.csv / _D1.csv, MetaQuotes-Demo server, final forming row
# dropped by load_bars).  Compared set = the trend-FILTERED trades (`filtered` True), i.e. Study 17's actual trades,
# plus, for mismatch classification only, the full signal list (filtered or not).
REFERENCE_MODULE = "study17_candlestick"
DATA_SERVER = "MetaQuotes-Demo"              # the tester must be connected to this server (read from the tester report/log)

# ---- comparison window (server time, both engines restricted to it) -----------------------------
# Study 17's H1 data start 2018-01-02 00:00 and the last bar USED is 2026-12-15 10:00 (the 11:00 row was the forming bar
# when fetched).  A trade needs bars t..t+4, so the last Python entry is the open of bar t+1 with t+4 <= 10:00.
WINDOW_START = "2018-01-02 00:00"            # entry_time >= this
WINDOW_END_ENTRY = "2026-12-15 07:00"        # entry_time <= this (entry bar t+1; exit bar t+5 open <= 11:00)
# Real-tick coverage rule (decided now, because the broker's tick history depth is unknown): the tester is asked for the whole
# window.  If real ticks do not cover all of it, the comparison window STARTS at the first date the tester actually had
# real ticks for BOTH symbols (taken from the tester journal), and BOTH engines are restricted to that window.  The shortened
# window and its reason are stated at the top of the report.
MIN_WINDOW_DAYS = 365                        # shorter than this -> verdict INCONCLUSIVE (not AGREE, not DISAGREE)
MIN_PY_TRADES_PER_INSTRUMENT = 100           # fewer Python trades in the window -> INCONCLUSIVE

# ---- the Strategy Tester configuration (fixed; one run per instrument) ---------------------------
TESTER_MODEL = 4                             # 4 = "Every tick based on real ticks"
TESTER_EXECUTION_DELAY = 0                   # ExecutionMode 0 = no artificial delay; spread and prices are the real ticks'
TESTER_PERIOD = "H1"
TESTER_DEPOSIT = 10000
TESTER_CURRENCY = "USD"
TESTER_LEVERAGE = 100
TESTER_LOT = 0.01                            # fixed; P&L in money is irrelevant, only the trade log is compared
EA_NAME = "Study21_Candles"                  # mql5/Study21_Candles.mq5
EA_MAGIC = 21001
HEDGING_REQUIRED = True                      # overlapping signals stack as separate positions (Study 17 convention)

# ---- EA trade log (what the EA writes; see the .mq5 for the columns) ---------------------------------------------
# One ROW PER PATTERN SIGNAL at a completed bar t, whether or not the D1 filter lets it trade:
#   symbol, pattern, direction, signal_bar_time(t), d1_close, d1_sma, trend, filtered, entry_time, entry_bar_open,
#   entry_fill, spread_entry_pts, exit_bar_time(t+4), exit_bar_close, exit_time, exit_fill, spread_exit_pts, void_reason
# Bar prices are the TESTER'S OWN H1 bars (Bid-based, built from the real ticks); fills are the actual deal prices.
# The EA exits at the FIRST TICK AT OR AFTER the open of bar t+5 (it cannot act on the last tick of bar t+4); the
# bar-based exit price is the Close of bar t+4 read from the tester's series.  If bars t+1..t+4 are not consecutive
# the Study 17 rule says "no trade": the position is closed at the first opportunity and the row is marked void_reason
# = 'gap' and is EXCLUDED from the EA trade set (exactly as Python excludes it via consec_from).

# ---- gross pips (what X3 compares) ------------------------------------------------------------------------------
# gross_pips = direction * (exit price - entry price) / pip, pip = PIP_POINTS * point (Study 17's definition), with
# entry price = Open of the entry bar and exit price = Close of bar t+4, BOTH ENGINES FROM THEIR OWN BAR SERIES.  This is the
# Study 17 definition (a price move before costs).  Fill-based pips (ask/bid fills) INCLUDE the spread, so they are a
# different quantity; they are reported (spread-handling class) but are NOT what X3 compares.
PIP_POINTS = 10                              # same as Study 17

# ---- matching ------------------------------------------------------------------------------------------------------
# A Python trade and an EA trade MATCH when (instrument, entry_time, direction) are equal.  Several signals can share a key
# (stacked patterns): matching is by multiset (k identical keys on each side give min(k, k') matches).  The pattern label
# is not part of the key; label disagreements among matched keys are reported.

# ---- GATES (every gate must hold on EVERY instrument; the verdict is not pooled) -----------------------------------
GATE_X1_MAX_COUNT_REL_DIFF = 0.02            # |N_ea - N_py| / N_py <= 2%        (N = trades in the window, void excluded)
GATE_X2_MIN_MATCH_SHARE = 0.95               # matched / N_py >= 95%  AND  matched / N_ea >= 95%
GATE_X3_MAX_MEDIAN_PIPS_DIFF = 0.10          # |median(EA gross pips of matched) - median(Python gross pips of matched)| <= 0.1 pip
GATES = ("X1", "X2", "X3")
N_GATE_EVALUATIONS = len(GATES) * N_INSTRUMENTS
VERDICT_AGREE = "AGREE"                      # all of X1, X2, X3 pass on both instruments
VERDICT_DISAGREE = "DISAGREE"                # any gate fails on any instrument, window and sample sufficient
VERDICT_INCONCLUSIVE = "INCONCLUSIVE"        # window < MIN_WINDOW_DAYS, or < MIN_PY_TRADES_PER_INSTRUMENT, or the tester did not run on real ticks
GATES_COUNTED_IN_TALLY = len(GATES)          # three gates registered in results/gate_registry.csv (not 6: same criterion on two instruments)
# There is NO closing rule: this is a verification.  A DISAGREE does not change any Study 17 verdict by itself.

# ---- mismatch classes (every mismatch is assigned to exactly one; report counts and examples) -----------------------
MISMATCH_CLASSES = (
    "pattern_definition",   # the signal bar (instrument, bar t, pattern, direction) exists in one engine's full signal list and not the other's
    "d1_alignment",         # the signal exists in both but the D1 trend sign / filter outcome differs (D1 close, SMA, or which D1 bar is 'last completed')
    "entry_timing",         # signal and filter agree but the trade's entry time differs, or the EA never opened it (not void)
    "consecutive_gap",      # Python excludes (non-consecutive bars) and the EA marks void, or the reverse
    "price_difference",     # matched, but the two engines' bar-based gross pips differ by more than GATE_X3_MAX_MEDIAN_PIPS_DIFF on that trade
)
# Reported but NOT a mismatch count: spread handling = (EA fill-based pips - EA bar-based pips) over matched trades, median and
# p90, per instrument, and the EA's median entry/exit spread in pips.

# ---- decision procedure when the engines disagree (fixed now) ---------------------------------------------------
# 1. Do not change either engine.  2. For each mismatch class, decide from first principles (the Study 17 rule text above and
# in src/study17_candlestick.py) which engine implements the rule correctly on the listed examples; a tester-side data difference
# (tick-built bars vs the server's stored bars) is NOT a defect in either rule implementation and is reported as such.
# 3. A real defect in either engine is logged as a numbered bug in the README bug list (next number: 27) and fixed in its own
# commit with a regression test; the corrected engine is then re-run ONCE and both runs are reported.  Nothing is tuned to reach AGREE.

OUT_DIR = "results/study21"
EA_SOURCE = "mql5/Study21_Candles.mq5"

# =============================================================================================
