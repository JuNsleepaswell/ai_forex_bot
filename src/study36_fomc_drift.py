#!/usr/bin/env python3
"""
study36_fomc_drift.py -- Study 36: does the USD keep moving in the direction of an FOMC monetary-policy surprise over the following 1-5 days?

HYPOTHESIS (pre-registered): post-announcement drift of the USD over 1-5 days in the direction of the FOMC surprise (hawkish surprise = USD up); not the same-day reaction.  (Entry is the next D1 open
after the announcement date, so the announcement-day move is deliberately excluded.)

DATA.  The SF Fed 'Monetary Policy Surprises' series (mps.csv, from the U.S. Monetary Policy Event-Study Database, USMPD).  Credit: Federal Reserve Bank of San Francisco; Acosta, Ajello, Bauer, Loria and
Miranda-Agrippino (2025), 'Financial Market Effects of FOMC Communication: Evidence from a New Event-Study Database', SF Fed Working Paper 2025-30.  Official file links only (study36_fetch.py), terms
frbsf.org/site-policies (reproduction allowed if not for private gain and credited).  Raw files are git-ignored; derived events (results/study36/events.csv) are committed.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  What was looked at before this commit: the two official files were downloaded and their column descriptions, date coverage, event counts and the
sign counts of the surprise series were read (Step 0).  NO price, return or trade outcome was read.  The implementation is added in a LATER commit; tests/test_study36_fomc_drift.py fails if the constants
block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; committed BEFORE any price was read)
# =============================================================================================
STUDY = "Study 36"
HYPOTHESIS = "post-announcement drift of the USD over 1-5 days in the direction of the FOMC surprise; not the same-day reaction"
SOURCE = "Federal Reserve Bank of San Francisco, Monetary Policy Surprises (mps.csv) built from USMPD; Acosta, Ajello, Bauer, Loria and Miranda-Agrippino (2025), SF Fed WP 2025-30"

# EVENTS AND SURPRISE.  Every FOMC communication event in mps.csv with a decision date in [SCORE_FROM, SCORE_TO], scheduled AND unscheduled meetings (8 unscheduled), no size threshold.  The surprise is the
# column ME (monetary event: statement window plus press-conference window; percentage points).  Only the SIGN of ME is used: ME > 0 = hawkish, ME < 0 = dovish, ME == 0 = no trade (none occurs).  STMT (statement
# window only) is REPORT-ONLY.  There is NO dev/holdout split: nothing is tuned, so the primary test is ALL scored events; the code is checked on synthetic data only.  An event without a full 5-day hold in the
# local D1 data (either pair) is excluded from BOTH horizons.
SURPRISE_COL = "ME"
SCORE_FROM = "2010-01-01"
SCORE_TO = "2026-11-30"
EXPECTED_EVENTS = 142                          # verified from results/study36/events.csv on 2026-12-18 (before any price)
HALVES = (("2010-01-01", "2019-12-31"), ("2020-01-01", "2026-11-30"))
EXPECTED_HALF_EVENTS = (82, 60)

# TRADE RULE.  Hawkish (ME > 0): SHORT EURUSD and LONG USDJPY (long USD).  Dovish (ME < 0): the opposite (long EURUSD, short USDJPY).  Each event gives TWO trades per horizon; the two trades of one event are ONE
# bootstrap cluster.  ENTRY = the open of the first D1 bar of the pair whose date is strictly AFTER the decision date (a weekend or holiday falls through).  EXIT = the open of the h-th D1 bar after the entry bar.
# Trades overlap and are not netted.  Data: the local D1 files used by Studies 27/33/35.
PAIR_SIGN = {"EURUSD": -1, "USDJPY": +1}       # direction of the pair for a HAWKISH surprise
HORIZONS = (1, 5)
# COSTS: gross price move = direction x (exit - entry).  Net = gross - spread - commission + financing, with the Bug #30 corrected 13a round-trip SPREAD (spread only), the Fusion $4/lot round-trip commission
# through the contract size (Study 27 cost_price), and financing model B as in Studies 33/35 (pro rata by CALENDAR days held, days_held = (exit date - entry date) + 1, no triple-swap day, carry = Study 14 lagged
# policy-rate differential in the pair's sign convention, mark-up = Study 14 median G10 mark-up, credit positive, a missing month = 0 carry counted and reported).  RETURN: net return of a trade in BASIS POINTS OF
# NOTIONAL = 10,000 x net price / entry price, pooled across the two pairs.  Pips (0.01 USDJPY, 0.0001 EURUSD) are REPORT-ONLY.
# CORRECT: a trade is correct if its gross price move is > 0; a zero gross move is excluded from accuracy.
# PLACEBO (G2): always-long-USD = SHORT EURUSD and LONG USDJPY at EVERY scored event, same dates, entries, exits, pairs and costs, whatever the surprise sign.
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 36
NULL_SHUFFLES = 1000
NULL_SEED = 36
BLOCK = "event (the two pairs of one decision are one cluster; a decision's two horizons share a cluster)"
MIN_TRADES = 100                               # per horizon: fewer valid trades -> NOT EVALUABLE (all five gates of that horizon FAIL, p = 1)
MIN_HALF_TRADES = 40                           # G5 only: a half with fewer valid trades -> G5 NOT EVALUABLE (FAIL)

# GATES, per horizon h in HORIZONS (5 gates x 2 horizons = 10 gate comparisons counted in the tally):
#  G1: accuracy of the trades > 0.5, ONE-SIDED, event-clustered bootstrap recentred p; HOLM across the two horizons (sorted p: smallest < ALPHA / 2, then largest < ALPHA).
#  G2: mean net return (bp) of the strategy minus mean net return of the always-long-USD PLACEBO on the same events and pairs > 0, ONE-SIDED paired event bootstrap recentred p < ALPHA (the paired unit is the
#      event: mean over its two pairs of strategy net bp minus placebo net bp).
#  G3: mean NET RETURN per trade in basis points of notional (net of spread, commission and swap) > 0 (point estimate).
#  G4: mean NET RETURN (bp) per trade > the 95th percentile of the null of mean net return, the null being NULL_SHUFFLES permutations of the surprise SIGNS across ALL scored events (the number of hawkish and dovish
#      events is kept; an event's two pairs move together), costs and moves unchanged.  (The null of accuracy is reported, not gated.)
#  G5: mean net return (bp) per trade > 0 in BOTH halves (2010-2019 and 2020-2026 by decision date), point estimates, each half with at least MIN_HALF_TRADES valid trades.
# VERDICT (per study): CONFIRMED if, at SOME horizon h, G1 (Holm), G2, G3, G4 and G5 ALL pass; NOT CONFIRMED if G1 passes at some horizon but no horizon passes all five; KILLED if G1 fails at both horizons or
# both horizons are NOT EVALUABLE.  (As in Studies 33/35, a NOT EVALUABLE study is counted KILLED.)
GATES = ("G1", "G2", "G3", "G4", "G5")
GATES_COUNTED_IN_TALLY = 10
# MDE (report-only, per horizon and gate): accuracy MDE at 80% power, one-sided ALPHA, from the bootstrap SE of the accuracy; net-return MDE (bp) = (z_{1-ALPHA} + z_{0.8}) x bootstrap SE of the mean; the G2 MDE uses the
# paired-difference SE.  REPORT-ONLY (no gate): (a) the same statistics with STMT as the surprise; (b) the subset |ME| >= 0.01 percentage points (1 bp); (c) the same-day reaction of EURUSD and USDJPY over the USMPD
# monetary-event window against the sign of ME (percent, from the USMPD file) and the share of events where the following 1- and 5-day drift continues that reaction; (d) per pair, per half, scheduled vs
# unscheduled, raw gross pips, the accuracy null.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study36_fomc_drift.py)
# =============================================================================================
AMENDMENTS = []   # dated post-result decisions go here, outside the constants block
NOTES = [   # dated post-result notes (not amendments: nothing in the frozen rules changed)
    ("2026-12-18", "Positive net and G5 reflect USD drift around FOMC dates in 2010-2026, not the surprise sign; no follow-up rule derived from the placebo."),
]

import numpy as np  # noqa: E402


def direction(pair: str, sign: int) -> int:
    """+1 buy / -1 sell the pair: PAIR_SIGN[pair] x sign, sign = +1 hawkish (ME > 0), -1 dovish (ME < 0)."""
    if sign not in (1, -1):
        raise ValueError("a zero surprise is no trade")
    return PAIR_SIGN[pair] * sign


def locate(dates, decision_date, h: int):
    """Indices (entry, exit): entry = first bar whose date is strictly AFTER the decision date (weekend/holiday falls through), exit = h-th bar after the entry bar; None if the data end first."""
    d = np.asarray(dates, dtype="datetime64[D]")
    ie = int(np.searchsorted(d, np.datetime64(decision_date, "D"), side="right"))
    ix = ie + int(h)
    return None if ix >= len(d) else (ie, ix)


def trade(pair: str, sign: int, decision_date, h: int, dates, opens, spread: float, commission: float, carry_pa: float, markup_pa: float):
    """One (event, pair, horizon) trade in price units and basis points of notional.  net = direction x (exit - entry) - spread - commission + fin; fin = (direction x carry_pa - markup_pa) / 100 x days_held / 365 x entry
    (model B), days_held = calendar days (exit date - entry date) + 1; net_bp = 10,000 x net / entry.  correct = gross > 0 (None if gross == 0)."""
    loc = locate(dates, decision_date, h)
    if loc is None:
        return None
    ie, ix = loc
    d = direction(pair, sign)
    en, ex = float(opens[ie]), float(opens[ix])
    days = int((np.datetime64(dates[ix], "D") - np.datetime64(dates[ie], "D")).astype(int)) + 1
    gross = d * (ex - en)
    fin = (d * carry_pa - markup_pa) / 100.0 * days / 365.0 * en
    net = gross - spread - commission + fin
    return {"pair": pair, "decision_date": str(decision_date), "horizon": int(h), "direction": d, "entry_date": str(np.datetime64(dates[ie], "D")), "exit_date": str(np.datetime64(dates[ix], "D")),
            "entry": en, "exit": ex, "days_held": days, "gross": gross, "spread": spread, "commission": commission, "fin": fin, "net": net, "net_bp": 1e4 * net / en,
            "correct": None if gross == 0 else bool(gross > 0)}
