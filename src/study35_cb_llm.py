#!/usr/bin/env python3
"""
study35_cb_llm.py -- Study 35: can a small open-weight LLM with a documented training cutoff, reading ONLY the text of central-bank monetary-policy statements, predict the direction
of the 1- and 5-day post-announcement drift of the bank's currency against USD, on events AFTER its cutoff?

HYPOTHESIS (pre-registered): post-announcement drift over 1-5 days that a small LLM can read from statement tone; not the immediate reaction.  (Entry is the next D1 open after the
release, so the same-day reaction is deliberately excluded.)

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  What was looked at before this commit: the statement TEXTS were downloaded and indexed (counts, lengths, SHA-256, dates
read from the pages), one tiny prompt was run on the model with no market data, and a no-market-data VRAM dry run at 8k context used statement text.  NO label was generated and NO
price, return or rate-change outcome was read.  The implementation is added in a LATER commit; tests/test_study35_cb_llm.py fails if the constants block changes after the gates commit.
Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; committed BEFORE any label was generated or any price was joined)
# =============================================================================================
STUDY = "Study 35"
HYPOTHESIS = "post-announcement drift over 1-5 days that a small LLM can read from statement tone; not the immediate reaction"

# MODEL.  Llama 3.2 3B Instruct, Q4_K_M GGUF (bartowski/Llama-3.2-3B-Instruct-GGUF), run with llama.cpp release b13435 (CUDA 12.4 build) on the local RTX 3050 4 GB.
# Documented pretraining cutoff: December 2023 (Meta model card).  One model only; no second model, no prompt search.
MODEL_FILE = "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_SHA256 = "6c1a2b41161032677be168d354123594c0e6e67d2b9227c84f296ad037c728ff"
LLAMA_CPP_BUILD = "b13435"
MODEL_CUTOFF = "2023-12-31"
LEAK_BUFFER_MONTHS = 3
SCORE_FROM = "2024-04-01"            # first scored decision date (cutoff + 3-month buffer)
SCORE_TO = "2026-11-30"              # last scored decision date
TEMPERATURE = 0.0
RUNS_PER_EVENT = 1
CONTEXT_TOKENS = 8192
MAX_CHARS_PER_STATEMENT = 12000      # each statement truncated to its first 12,000 characters (the longest pair then stays under about 7k tokens)

# EVENTS.  Decision-day statements of six central banks, from the official sites (index: results/study35/events_index.csv for Fed, ECB, BoJ, BoE fetched politely with >= 5 s between
# requests; results/study35/manual_index.csv for RBA and BoC, which refuse scripted clients and were saved by hand in a browser).  RBNZ is excluded (user decision).  Non-commercial
# research use only (BoE and BoJ terms).  Raw statement texts are gitignored; only labels and statistics are committed.  Scored events per bank, verified from the indices on 2026-12-18:
# Fed 21, ECB 21, BoE 21, BoJ 21, RBA 21, BoC 21 = 126.  CONTEXT = the immediately preceding decision statement of the same bank (2024-03 and earlier statements serve only as context).
BANKS = ("Fed", "ECB", "BoE", "BoJ", "RBA", "BoC")
PAIR = {"Fed": "EURUSD", "ECB": "EURUSD", "BoE": "GBPUSD", "BoJ": "USDJPY", "RBA": "AUDUSD", "BoC": "USDCAD"}
# SIGN: +1 if a hawkish statement is bought as the pair (the bank's currency is the base), -1 if it is sold (USD is the base, or the bank is the Fed whose hawkishness strengthens USD)
SIGN = {"Fed": -1, "ECB": +1, "BoE": +1, "BoJ": -1, "RBA": +1, "BoC": -1}
EXPECTED_SCORED_EVENTS = {"Fed": 21, "ECB": 21, "BoE": 21, "BoJ": 21, "RBA": 21, "BoC": 21}
MIN_BANK_EVENTS = 20                 # a bank with fewer scored events in the final indices is dropped (all six meet it)

# PROMPT.  Input: the PREVIOUS statement and the CURRENT statement (each truncated as above).  MASKING: bank names, institution names (e.g. 'Federal Reserve', 'FOMC', 'European Central
# Bank', 'Governing Council', 'Monetary Policy Committee', 'Bank of Japan', ...) and dates (day, month, year, quarter-year expressions) are replaced by fixed tokens; NOTHING else is masked
# (currency, country and economic terms are kept).  The model is asked whether the CURRENT statement is more hawkish (tighter or less accommodative) or more dovish than the PREVIOUS one.
# PRIMARY LABEL (forced binary): decoding is constrained by a grammar to exactly one of {hawkish, dovish}; every event gets a direction and is traded.  Greedy decoding, temperature 0, one run.
# REPORT-ONLY (no gate): (a) a separate three-way run with the grammar {hawkish, neutral, dovish}; its labels, its trades (neutral = no trade) and its accuracy are reported but gate nothing;
# (b) the log-probability of the chosen stance token (confidence) and accuracy by confidence tercile; (c) the label distribution per bank and overall (share hawkish / dovish / neutral).
LABELS_PRIMARY = ("hawkish", "dovish")
LABELS_REPORT = ("hawkish", "neutral", "dovish")

# TRADE RULE.  Direction = SIGN[bank] * (+1 hawkish, -1 dovish) on PAIR[bank].  ENTRY = the open of the first D1 bar of the pair whose date is strictly AFTER the decision date (the data file's
# own date column; a weekend or holiday falls through to the next available bar).  EXIT = the open of the h-th D1 bar after the entry bar, h in HORIZONS.  Each (event, horizon) is one trade;
# trades overlap and are not netted.  Data: the local D1 files used by Studies 27/33.
HORIZONS = (1, 5)
# COSTS: gross price move = direction x (exit - entry).  Net = gross - spread - commission + financing, with the Bug #30 corrected 13a round-trip SPREAD (median, spread only) for the pair,
# the Fusion $4/lot round-trip commission converted through the contract size (Study 27 cost_price), and financing model B as in Study 33 (pro rata by CALENDAR days held, days_held =
# (exit date - entry date) + 1, no triple-swap day, carry = Study 14 lagged policy-rate differential in the pair's sign convention, mark-up = Study 14 median G10 mark-up, credit positive, a
# missing month = 0 carry counted and reported).  RETURN: net return of a trade in BASIS POINTS OF NOTIONAL = 10,000 x net price / entry price, where net price = direction x (exit - entry) - spread - commission + financing (all in price units of the pair); returns are pooled across pairs.
# Pips (0.01 for USDJPY, 0.0001 otherwise) per pair are REPORT-ONLY.
# CORRECT: a trade is correct if its gross price move is > 0; a zero gross move is excluded from accuracy.
# BASELINE (for G2): direction of the policy-rate change at the event (+1 hike = hawkish, -1 cut = dovish, hold = no baseline call), read from the decision text of the same statement (rate decision
# sentence), cited per event; events where the baseline calls a direction are the COMMON events.
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 35
NULL_SHUFFLES = 1000
NULL_SEED = 35
BLOCK = "event (one cluster per decision; a decision's two horizons share a cluster)"
MIN_TRADES = 60                      # per horizon: fewer valid trades -> NOT EVALUABLE (all four gates of that horizon FAIL, p = 1)
MIN_COMMON_EVENTS = 25               # G2 only: fewer common events -> G2 NOT EVALUABLE (FAIL)

# GATES, per horizon h in HORIZONS (4 gates x 2 horizons = 8 gate comparisons counted in the tally):
#  G1: accuracy of the primary binary labels > 0.5, ONE-SIDED, event-clustered bootstrap recentred p; HOLM across the two horizons (sorted p: smallest < ALPHA / 2, then largest < ALPHA).
#  G2: accuracy of the LLM minus accuracy of the rate-change baseline on the COMMON events > 0, ONE-SIDED paired event bootstrap recentred p < ALPHA (needs >= MIN_COMMON_EVENTS).
#  G3: mean NET RETURN per trade in basis points of notional (net of spread, commission and swap) > 0 (point estimate).
#  G4: mean NET RETURN (bp) per trade > the 95th percentile of the null of mean net return, the null being NULL_SHUFFLES permutations of the LLM's primary labels WITHIN each bank (class counts per bank kept),
#      costs and moves unchanged.  (The null of accuracy is reported, not gated.)
# VERDICT (per study): CONFIRMED if, at SOME horizon h, G1 (Holm), G2, G3 and G4 ALL pass; NOT CONFIRMED if G1 passes at some horizon but no horizon passes all four; KILLED if G1 fails at both
# horizons or both horizons are NOT EVALUABLE.  (Following Study 33, a NOT EVALUABLE study is counted KILLED.)
GATES = ("G1", "G2", "G3", "G4")
GATES_COUNTED_IN_TALLY = 8
# MDE (report-only, per horizon and gate): accuracy MDE at 80% power, one-sided ALPHA, from the bootstrap SE of the accuracy; net-return MDE (bp) = (z_{1-ALPHA} + z_{0.8}) x bootstrap SE of the mean;
# the G2 MDE uses the paired-difference SE.  REPORT-ONLY (no gate): per-bank and per-pair accuracy, net pips and net bp, the three-way run, confidence terciles, label distribution, raw gross pips,
# the leak-buffer sensitivity (events from 2024-01-01 instead of 2024-04-01), and the same statistics on the 2022-2023 events (IN-cutoff, contaminated by training and labelled as such; NOT a gate).
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study35_cb_llm.py)
# =============================================================================================
AMENDMENTS = [   # dated; outside the constants block
    ("2026-12-18", "Owner-approved change BEFORE any label was generated: G3 and G4 use the mean net RETURN per trade in basis points of notional (net of costs and swap), not pooled pips; pips per pair stay report-only. The constants block, the registry rows and the freeze-test pin were updated; nothing else changed."),
]

import numpy as np  # noqa: E402


def direction(bank: str, label: str) -> int:
    """+1 buy / -1 sell the bank's pair: SIGN[bank] x (+1 hawkish, -1 dovish)."""
    return SIGN[bank] * {"hawkish": 1, "dovish": -1}[label.lower()]


def locate(dates, decision_date, h: int):
    """Indices (entry, exit) in the pair's D1 date array: entry = the first bar whose date is strictly AFTER the decision date (a weekend or holiday falls through to the next bar), exit = the
    h-th bar after the entry bar.  None if the data end before the exit bar."""
    d = np.asarray(dates, dtype="datetime64[D]")
    ie = int(np.searchsorted(d, np.datetime64(decision_date, "D"), side="right"))
    ix = ie + int(h)
    return None if ix >= len(d) else (ie, ix)


def trade(bank: str, label: str, decision_date, h: int, dates, opens, spread: float, commission: float, carry_pa: float, markup_pa: float):
    """One (event, horizon) trade in PRICE units and basis points of notional.  net = direction x (exit - entry) - spread - commission + fin; fin = (direction x carry_pa - markup_pa) / 100 x days_held / 365
    x entry (model B), days_held = calendar days (exit date - entry date) + 1; net_bp = 10,000 x net / entry.  correct = gross > 0 (None if gross == 0)."""
    loc = locate(dates, decision_date, h)
    if loc is None:
        return None
    ie, ix = loc
    d = direction(bank, label)
    en, ex = float(opens[ie]), float(opens[ix])
    days = int((np.datetime64(dates[ix], "D") - np.datetime64(dates[ie], "D")).astype(int)) + 1
    gross = d * (ex - en)
    fin = (d * carry_pa - markup_pa) / 100.0 * days / 365.0 * en
    net = gross - spread - commission + fin
    return {"bank": bank, "decision_date": str(decision_date), "horizon": int(h), "direction": d, "entry_date": str(np.datetime64(dates[ie], "D")), "exit_date": str(np.datetime64(dates[ix], "D")),
            "entry": en, "exit": ex, "days_held": days, "gross": gross, "spread": spread, "commission": commission, "fin": fin, "net": net, "net_bp": 1e4 * net / en,
            "correct": None if gross == 0 else bool(gross > 0)}
