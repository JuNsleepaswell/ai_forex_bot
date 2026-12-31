#!/usr/bin/env python3
"""
study38_holdout.py -- Study 38 HOLDOUT for B (Breedon and Ranaldo EURUSD intraday pattern): B-short and B-long on a window that no Study 38 output used.  Pre-registered 2026-12-31; the constants block is frozen by
tests/test_study38_holdout.py.  The rules, costs and stop are Study 38's (src/study38_flow.py), unchanged; only the data window and the gates are new.

WHY THIS WINDOW.  The Study 38 run used EURUSD H1 only from the primary file (last bar 2026-01-22 13:00) and never read the study17_demo file.  Its report-only M1 checks, however, priced B on EURUSD M1 bars from
2026-09-24 to 2026-12-30 and printed the results (B-short +0.53, B-long -10.18 net pips).  Those days are therefore NOT clean: the holdout ends on 2026-09-23 (the day before the M1 file's first trading day in the
run), and 2026-09-24 .. 2026-12-14 is reported DESCRIPTIVELY, labelled as seen.  Nothing from 2026-01-23 on was read before this block was written except the overlap check below (restricted to bars up to
2026-01-22 13:00) and the SHA-256 and row count of the window's CSV lines (computed, not displayed).
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-31; committed BEFORE any holdout bar was looked at)
# =============================================================================================
STUDY = "Study 38 holdout"
HYPOTHESES = ("B_short", "B_long")
GATES = ("G1", "G4")
GATES_COUNTED_IN_TALLY = 4                 # 2 hypotheses x 2 gates, counted in results/gate_registry.csv even if killed
# DATA.  data/study17_demo/EURUSD_H1.csv (the same demo export as Study 37; bar label = bar OPEN time on the server clock = London + 2 h; the final row, the bar still forming, is dropped).  Window = event days from
# HOLDOUT_FIRST to HOLDOUT_LAST inclusive (London business days, weekday and not an England bank holiday, outside 24 Dec .. 2 Jan; no Bug #31 correction: 2026).  The window's bars are pinned: the CSV lines whose
# label lies in 2026-01-23 00:00 .. 2026-09-23 23:00, joined with newline, have SHA-256 WINDOW_SHA256 and WINDOW_ROWS lines.
SOURCE_REL = "data/study17_demo/EURUSD_H1.csv"
HOLDOUT_FIRST = "2026-01-23"
HOLDOUT_LAST = "2026-09-23"
WINDOW_ROWS = 4169
WINDOW_SHA256 = "701e69d9b5290c2204ee50e2a6e9b76cb5eea4619b0a453dcea2a69b3fac7ec0"
TAIL_FIRST, TAIL_LAST = "2026-09-24", "2026-12-14"                      # descriptive only: seen through the earlier M1 report-only check
# OVERLAP CHECK (a condition of evaluability): the source must equal the primary Study 38 source (the sharing-folder EURUSD_H1.csv, Bug #31 corrected) bar for bar on every bar of the primary file (2018-01-02 ..
# 2026-01-22 13:00 server time): the same set of labels, and Open, High, Low and Close within OVERLAP_TOL.  Observed before this commit, on those bars only: 50,064 bars, 0 mismatches.  Any mismatch -> NOT EVALUABLE.
OVERLAP_TOL = 1e-6
OVERLAP_BARS_EXPECTED = 50064
# RULES: B-short and B-long exactly as in src/study38_flow.py: short 07:00 -> 13:00 London, long 13:00 -> 21:00 London (the H1 mapping of 20:45; 15 minutes late), open to open, 60-pip catastrophe stop, the Bug #30
# corrected Study 13a EURUSD spread of 1.00 point plus $4 per lot round trip commission (0.4 pip), pips as net = gross - cost, STRESS = 2x spread and 2x commission.  No swap; no trade crosses server 00:00 (asserted).
SPREAD_POINTS_EURUSD = 1.00
STOP_PIPS = 60
STRESS_MULT = 2.0
# CLOCK CHECK (a condition of evaluability): the ECB EUR/USD reference rate (14:15 Berlin) lies inside the high-low range of the H1 bar containing that instant (tolerance 0.00005) on at least ECB_MIN_HIT of the
# window's ECB days; the +-1 hour gap is REPORTED, not gated (Study 38 showed the gap rule is power-limited in calm years: 2024 and 2025 missed it with a hit rate of 1.000).  Fail -> NOT EVALUABLE.
ECB_MIN_HIT = 0.95
ECB_TOL = 0.00005
# GATES, per hypothesis.  Statistic = mean NET pips per trade; block = ISO week of the London date; BOOT_DRAWS draws, BOOT_SEED, one-sided recentred (p = share of draws with mean* - mean_hat >= mean_hat).
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 38
MIN_TRADES = 100
#  G1: mean net pips > 0 with the HOLM-adjusted p < ALPHA over the TWO hypotheses (B_short, B_long).
#  G4: mean net pips > 0 at STRESS_MULT x costs.
# VERDICT per hypothesis: NOT EVALUABLE = fewer than MIN_TRADES trades, or the overlap or clock check fails.  Otherwise CONFIRMED = G1 and G4 pass; KILLED = the mean net pips <= 0; NOT CONFIRMED = everything else.
# MDE (report-only): (z_{0.95} + z_{0.80}) x the bootstrap standard error of the mean net pips, next to the observed mean.
# REPORT-ONLY: gross and net per trade in pips; the circular time-shift null of Study 38 (same shift rule, shifts on this window; the gross and net mean and 95th percentile, so the EURUSD drift in the window is
# visible); halves; per month; stop exits; the tail window TAIL_FIRST .. TAIL_LAST (labelled SEEN); the Study 38 frozen and AMENDED B figures next to it.  There is no G2 or G3 here: the holdout has about 170 trades per
# hypothesis, too few for the 30-trade-per-half rule to be informative, and the shift null is shown, not gated.
# KNOWN LIMITS: about 170 trades per hypothesis: the MDE is several pips; B-long exits 15 minutes late; the Study 13a spread is a session median; bars are bids.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study38_holdout.py)
# =============================================================================================
AMENDMENTS = []
NOTES = []

import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import study38_flow as F  # noqa: E402

OUT = os.path.join(REPO, "results", "study38")


def load_source() -> tuple:
    """-> (bars of the demo file with the forming row dropped, window rows, window SHA-256)."""
    p = os.path.join(REPO, SOURCE_REL)
    lines = [ln.rstrip("\r\n") for ln in open(p, encoding="utf-8")][1:]
    w = [ln for ln in lines if "2026-01-23 00:00:00" <= ln[:19] <= "2026-09-23 23:00:00"]
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]
    return df, len(w), hashlib.sha256("\n".join(w).encode()).hexdigest()


def overlap_check(demo: pd.DataFrame) -> dict:
    prim = F.load_bars("EURUSD_H1.csv").df
    d = demo[demo.index <= prim.index[-1]]
    same_labels = bool(len(d) == len(prim[prim.index >= demo.index[0]]) and d.index.equals(prim[prim.index >= demo.index[0]].index))
    j = prim.join(d, how="inner", rsuffix="_d")
    ok = np.ones(len(j), bool)
    for c in ("Open", "High", "Low", "Close"):
        ok &= np.isclose(j[c], j[c + "_d"], rtol=0, atol=OVERLAP_TOL)
    return {"bars": int(len(j)), "mismatches": int((~ok).sum()), "same_labels": same_labels, "pass": bool(same_labels and ok.all() and len(j) == OVERLAP_BARS_EXPECTED)}
