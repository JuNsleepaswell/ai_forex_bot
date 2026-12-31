#!/usr/bin/env python3
"""
study38_flow.py -- Study 38: PUBLISHED INTRADAY FLOW EFFECTS, post-publication tests on FX bars.  Five pre-registered hypotheses, one Holm family:
  A1  Gotobi pre-fix (USDJPY long into the Tokyo 09:55 fix on gotobi days), A2  post-fix fade (short after it),
  B-short / B-long  Breedon and Ranaldo EURUSD intraday pattern (short London morning, long London afternoon),
  C   Krohn, Mueller and Whelan WM/Reuters 4pm fix reversal (long USD into the fix, short USD after it; EURUSD and GBPUSD pooled, both legs).

SOURCES (design basis; parameters are the papers' own, NO tuning): Ito, T. and Yamada, M. (2017), 'Puzzles in the Tokyo fixing in the forex market: order imbalances and Bank pricing', NBER WP 23847 (gotobi
days, the 09:55 JST fix); Breedon, F. and Ranaldo, A. (2013), 'Intraday patterns in FX returns and order flow', Journal of Money, Credit and Banking 45(5), 953-965 (foreign currency depreciates during its home
trading hours and appreciates during the counterpart's: the euro weakens vs the USD during European hours, strengthens during US hours); Krohn, I., Mueller, P. and Whelan, P. (2024), 'Foreign exchange fixings
and returns around the clock', Journal of Finance 79(1), 541-578 (USD appreciates into the London 4pm fix and depreciates after it).  All three were published before the sample starts or, for C, partly inside it.

STATUS AT FIRST COMMIT: constants and gates ONLY.  Looked at before this commit: file names, first and last timestamps and row counts of the M15 / H1 files, the depth of the terminal's M1 history (a 100,000-bar cap: first
bar 2026-09-23 server time, which covers no sample), one ECB reference-rate check on that M1 (hit rate 95.5%), the Bug #30 spread table.  NO FX price, return or trade outcome of any sample window was computed.
Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the block.  tests/test_study38_flow.py fails if the block changes after the gates commit.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-31; committed BEFORE any sample price was read)
# =============================================================================================
STUDY = "Study 38"
HYPOTHESES = ("A1", "A2", "B_short", "B_long", "C")
GATES = ("G1", "G2", "G3", "G4")
GATES_COUNTED_IN_TALLY = 20                # 5 hypotheses x 4 gates, each a separate test, counted in results/gate_registry.csv even if killed

# DATA (ONE consistent source per rule; the finest data covering the rule's WHOLE sample; the files are the raw 2009-2026 exports in the sharing folder, found at SHARING_DIR or $AI_FOREX_SHARING_DIR; pinned by
# size and SHA-256 so a different file fails the test).  Bar label = bar OPEN time on the server clock.  Server clock: server = London wall clock + 2 hours, ALWAYS (UTC+2 winter, UTC+3 EU summer; the switch is
# the London switch, 01:00 UTC on the last Sundays of March and October); validated for this broker by Study 27 for 2018-2026 and re-validated here (CLOCK CHECKS).  Bug #31: labels before 2014-11-24 are one hour early:
# bug31_clock.correct_clock is applied to every file before use (only B's first 11 months are affected).  No M1 data are used for any primary test: the terminal keeps only the last 100,000 M1 bars (first
# 2026-09-23), outside every sample; those M1 bars are used for report-only exact-time checks only.
SHARING_DIR = "D:/ai_forex_bot_sharing/data"
DATA_PINS = {
    "USDJPY_M15.csv": (22343770, "31a5faa0c0f5222b23934e4a120a912ba27395f10ada962f3685fa3c65fe9c7c"),
    "EURUSD_M15.csv": (5822590, "c3f9d263249f8e4cbbb67f261405d8dc068f443973714d39b0f4ddccb8055935"),
    "GBPUSD_M15.csv": (6142256, "abdbcf189ef857058c1084803e504d8707905f8e5ad5c04a0f1d09c38be3492c"),
    "EURUSD_H1.csv": (6016225, "698f625c4f38d1cfd0dc5ae08d045c0221015ff2f487ac1047eac47693408906"),
    "GBPUSD_H1.csv": (6432798, "8bbf8387b594c7b6215b592aadf75c7e49400070d5e82289680ec09d3bc7ee7e"),
}
PRIMARY_DATA = {"A1": "USDJPY_M15.csv", "A2": "USDJPY_M15.csv", "B_short": "EURUSD_H1.csv", "B_long": "EURUSD_H1.csv", "C": ("EURUSD_M15.csv", "GBPUSD_M15.csv")}
CLOCK_RULE = "london_plus_2"
LONDON_MINUS_SERVER_H = -2
M1_EXACT_CHECK_FILES = "data/study38_raw/{USDJPY,EURUSD,GBPUSD}_M1.csv"      # report-only exact-time checks on the last ~3 months (2026-09-23 on), git-ignored

# RULES.  Entry and exit are at the OPEN of the bar that starts at the rule's time on the data's grid; where a published time is off the grid it is mapped to the NEAREST grid time and the approximation is
# stated; a stop is checked on bar highs and lows (the stop wins if one bar holds both a stop and the exit), filled at the worse of the stop and the bar open.  One position per rule and day.  Spread: Bug #30
# corrected Study 13a MEDIAN spread, round trip, in broker points (1 point = 0.1 pip): EURUSD 1.00, GBPUSD 1.87, USDJPY 1.33; commission = $4 per lot round trip through the contract size, converted to PIPS PER TRADE
# AT THAT TRADE'S OWN ENTRY PRICE: commission pips = 4.00 x (entry price if the quote currency is JPY else 1) / LOT_UNITS / pip size (EURUSD, GBPUSD: 0.4 pip; USDJPY: 4 x entry / 100,000 yen = 0.6 pip at 150).
# A1 / A2 SPREAD (the primary cost for USDJPY on A): max(the Study 13a USDJPY median above, the MEAN of the F1 dry-run SPREAD_SAMPLE USDJPY spread, in points, over the samples whose UTC time lies inside 23:00-01:30
# UTC: server hours 01, 02, 03 in EU winter and 02, 03, 04 in EU summer; per sample the 60-second-window mean 'win_mean_all', or for a legacy sample the single-tick (ask - bid) / point; HOLIDAY_DATES, MARKET_CLOSED and
# tick-invalid samples excluded; only the hourly labels SPREAD_H00..SPREAD_H04 are used, ENTRY_01_00 and S1_EXIT_CHECK are not, so no instant is counted twice).  Both numbers and the chosen one are stated in FINDINGS; the samples used are saved to results/study38/f1_spread_samples.csv.  The F1 private log is only READ.  STRESS = STRESS_MULT x that
# spread and x the commission.  B and C use the Study 13a spreads above.  No financing: NO trade crosses server 00:00 (the rollover); the run ASSERTS it and reports the count.
SPREAD_POINTS = {"EURUSD": 1.00, "GBPUSD": 1.87, "USDJPY": 1.33}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3}
PIP_SIZE = {"EURUSD": 1e-4, "GBPUSD": 1e-4, "USDJPY": 1e-2}
COMMISSION_USD_PER_LOT_RT = 4.00
LOT_UNITS = 100_000.0
QUOTE_JPY = ("USDJPY",)
F1_SPREAD_PIN_NOTE = "read from the F1 private dry-run log (gitignored), path $F1_PRIVATE_DRYRUN_LOG or D:/ai_forex_bot_f1/forward_f1/private/dryrun_fills.jsonl; the samples used are copied to results/study38/f1_spread_samples.csv"
STRESS_MULT = 2.0                          # G4: spread AND commission doubled
# A1 / A2 -- USDJPY, M15, sample 2018-01-01 .. 2026-01-05 (the file's last bar).  Event day D = an effective gotobi day (src/study38_calendar.py: 5, 10, 15, 20, 25, 30 each moved BACK to the preceding Tokyo
#   business day, plus the last Tokyo business day, duplicates merged; Tokyo business day = weekday, not a Japanese national holiday per `holidays` 0.111 (pinned), not 31 Dec, 1-3 Jan).
#   A1: LONG USDJPY from 23:00 UTC on the calendar day before D (08:00 Tokyo) to 00:55 UTC on D (09:55 Tokyo); 25-pip stop (0.25 yen).  Entry = open of the 23:00 UTC bar (exact).  Exit = open of the 01:00 UTC
#       bar: 00:55 is off the M15 grid, so the exit is 5 minutes late (APPROXIMATION).
#   A2: SHORT USDJPY from 00:55:30 UTC to 01:30 UTC on D; 12-pip stop (0.12 yen).  Entry = open of the 01:00 UTC bar (4.5 minutes late, APPROXIMATION; the 00:55-01:00 move belongs to neither rule).  Exit = open of
#       the 01:30 UTC bar (exact).
#   PLACEBO: the same windows, directions, stops and costs on every OTHER Tokyo business day of the sample.
# B -- EURUSD, H1, sample 2014-01-01 .. 2026-01-22 (the file's end), every London business day (weekday, not an England bank holiday) outside 24 Dec .. 2 Jan; London time = server time minus 2 h exactly.
#   B_short: SHORT 07:00 -> 13:00 London (open of the 07:00 bar to open of the 13:00 bar, exact).  B_long: LONG 13:00 -> 20:45 London: 20:45 is off the H1 grid, so the exit is the open of the 21:00 London bar
#       (15 minutes late, APPROXIMATION; the exact-time M15 version exists from 2022-01-13 and is REPORT-ONLY).  Each leg has its own 60-pip catastrophe stop (0.0060).
#   Sample start rule (clock): the first calendar year Y such that the ECB check (below) passes for every year from Y to 2025 on EURUSD H1; Y = 2014 if all pass.  Pre-2014-11-24 data are Bug #31 corrected first.
# C -- EURUSD and GBPUSD, M15, PRIMARY sample 2022-01-13 .. 2026-01-22 (the M15 files' range; M1 does not cover 2019 on, so the exact-time primary is the M15 era), London business days, skipping the LAST London
#   business day of every calendar month (every month-end and every quarter-end); no stop.  Long USD = SHORT the pair.
#   leg 1: long USD 15:00 -> 15:59 London: exit = open of the 16:00 bar (1 minute late, APPROXIMATION).  leg 2: short USD (LONG the pair) 16:01 -> 17:30 London: entry = open of the 16:00 bar (1 minute early,
#   APPROXIMATION), exit = open of the 17:30 bar (exact).  One hypothesis C: all trades of both legs and both pairs pooled.  REPORT-ONLY: the H1 version for 2019-01-01 .. 2026-01-22 (leg 1 15:00 -> 16:00,
#   leg 2 16:00 -> 17:00, i.e. the 17:00 London bar open; 30 minutes early) and each leg and pair separately.
# STATISTIC.  Per trade: NET PIPS = direction x (exit - entry) / pip size - (spread points x point size + commission price) / pip size.  GROSS PIPS = the same without costs.  Unit of analysis = the trade; a
#   hypothesis' series = all its trades in date order (C: both legs, both pairs).  MIN_TRADES = 100 (fewer -> NOT EVALUABLE), MIN_HALF_TRADES = 30.
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 38
NULL_DRAWS = 1000
NULL_SEED = 38
BLOCK = "ISO week of the trade's event date (A: the Tokyo date D; B and C: the London date); all trades of a week are one cluster"
MIN_TRADES = 100
MIN_HALF_TRADES = 30
# GATES, per hypothesis:
#  G1: mean NET pips > 0 with the one-sided recentred block-bootstrap p-value (BOOT_DRAWS draws of weeks with replacement, seed BOOT_SEED; p = share of draws with mean* - mean_hat >= mean_hat), HOLM-adjusted
#      across the five hypotheses at ALPHA (Holm step-down on the five p-values; the hypothesis passes if its adjusted p < ALPHA).
#  G2: A1 and A2 -- the mean net pips on gotobi days exceeds the 95th percentile of the PLACEBO null: NULL_DRAWS random subsets (without replacement, seed NULL_SEED) of the placebo days of the same size as the
#      number of gotobi trades, mean net pips of each.  B_short, B_long, C -- the mean net pips exceeds the 95th percentile of the CIRCULAR TIME-SHIFT null: the same window length and rule, same direction, same
#      days and costs, with entry and exit both moved by s, s = every NON-ZERO multiple of the grid step (H1: 1 hour, M15: 15 minutes), positive or negative, for which the whole window (for C: from the first
#      leg's entry to the second leg's exit) stays inside ONE server calendar day [00:00, 24:00): a shifted window that would cross server 00:00 (hence also any weekend) is EXCLUDED, and the zero shift (the
#      rule itself) is excluded.  The windows sit on the actual bars of the same day; a shifted trade whose bar is missing is dropped for that shift.  The null is the set of the mean net pips over the remaining
#      shifts; the NUMBER OF SHIFTS REMAINING per rule is reported (server windows: B_short 09:00-15:00 -> 18 shifts, B_long 15:00-23:00 -> 15, C 17:00-19:30 -> 86 on M15).  C shifts both legs together.
#  G3: mean net pips > 0 in BOTH halves (the earlier ceil(n/2) trades by date, then the rest), each half at least MIN_HALF_TRADES.
#  G4: mean net pips > 0 with STRESS_MULT x spread and commission.
# VERDICT per hypothesis: NOT EVALUABLE = fewer than MIN_TRADES trades, or its clock check failed (below); it is reported as such and is not a kill.  Otherwise: CONFIRMED = G1, G2, G3, G4 all pass.
#   KILLED = the mean net pips <= 0 (with at least MIN_TRADES trades).  NOT CONFIRMED = everything else (net mean > 0 but at least one gate fails).  The report lists every gate and the Holm table; a NOT EVALUABLE
#   hypothesis stays in the Holm family with p = 1.
# MDE (report-only): (z_{1-ALPHA} + z_{0.80}) x the bootstrap standard error of the mean net pips, per hypothesis, next to the observed mean.
# CLOCK CHECKS (reported, thresholds fixed here).  V3: the ECB EUR/USD reference rate (14:15 Berlin, eurofxref-hist, results/bug31/ecb_eurofxref_2010_2026.csv) lies inside the high-low range of the data bar
#   containing that instant (tolerance 0.00005) on at least ECB_MIN_HIT of the days, and the hit rate at a +-1 hour shift is at least ECB_SHIFT_MIN_GAP lower; run per calendar year on EURUSD H1 (2014-2025,
#   after the Bug #31 correction) and on the M15 files (their whole range), and on the terminal M1 (2026-09-23 on; already 95.5% on 67 days).  USDJPY has no direct ECB rate: V3J uses the implied USDJPY =
#   EUR/JPY / EUR/USD from the same ECB file against the USDJPY M15 bar, tolerance ECB_TOL_JPY, thresholds ECB_MIN_HIT_JPY and ECB_SHIFT_MIN_GAP, POOLED over the whole A sample (2018-01-01 .. 2026-01-05, at shift 0
#   and at +-1 hour): if the pooled hit rate is below ECB_MIN_HIT_JPY (or a +-1 h shift is not at least ECB_SHIFT_MIN_GAP lower), A1 AND A2 are NOT EVALUABLE.  For the EURUSD checks a year that fails is DROPPED from
#   the sample (B: the sample-start rule above; C: its years on M15); a hypothesis whose whole sample fails is NOT EVALUABLE.  Study 22's tick data needed a US-DST rule until 2022: it does not apply to this broker's bars (Study 27).
ECB_MIN_HIT = 0.95
ECB_SHIFT_MIN_GAP = 0.20
ECB_TOL = 0.00005
ECB_MIN_HIT_JPY = 0.90
ECB_TOL_JPY = 0.02
# REPORT-ONLY (no verdict): gross vs net per trade in pips per hypothesis, leg, pair and year; stop-hit counts; the exact-time versions named above (B-long M15 2022+, C H1 2019+, the M1 last-3-months checks);
# the trades-per-week and median hold; the F1 dry-run SPREAD_SAMPLE medians at server hours 01-03 next to the Study 13a spread for A (n is small, from 2026-12-22); the 2x costs per hypothesis; the net mean in bp of
# notional; the Holm-unadjusted p; the null distributions' median and 95th percentile; the number of trades dropped per reason (missing bar, data end, stop on the entry bar).
# KNOWN LIMITS (noted, not gated): the Study 13a spread is a daily-session median, not the spread at 23:00-01:30 UTC or the fixes (a raw-spread demo account has many zero spreads; demo spreads may differ from live);
# bars are bids; the grid approximations above; C is only partly post-publication (published 2024, sample 2022-2026); B's long leg exits 15 minutes late; the Holm family has five members, the joint CONFIRMED
# verdict of one hypothesis does not need the others to pass.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study38_flow.py)
# =============================================================================================
AMENDMENTS = [   # dated, POST-RESULT; the frozen verdicts stay the official ones
    ("2026-12-31", "Amendment 1 (post-result, non-confirmatory): clock gating for B and C = pooled hit rate and +-1 h gap over the whole span (Study 27 style, hit >= 0.95, gap >= 0.20) AND every year's hit rate >= 0.95; the per-year gap rule is dropped.  Reported next to the frozen verdicts in results/study38/FINDINGS.md, every amended verdict labelled 'AMENDED, post-result, non-confirmatory'.  Rules, costs, stops, gates and the Holm family are unchanged; A1 and A2 are unaffected."),
]   # dated post-result decisions go here, outside the constants block
NOTES = [   # dated implementation notes (nothing in the frozen rules changed)
    ("2026-12-31", "The frozen block's parenthetical shift counts (B_short 18, B_long 15, C 86) are one too high for B_short and C: its own rule (the window must stay inside [00:00, 24:00) with the last exit label <= 24:00 minus one grid step) gives B_short 17, B_long 15, C 85; the rule is what is implemented, the counts are what the run reports."),
    ("2026-12-31", "STUDY CLOSED (owner decision): the frozen verdicts are official; Amendment 1's B-short CONFIRMED is post-result and superseded by the pre-registered holdout (src/study38_holdout.py: B-short and B-long both KILLED).  No per-year or sub-period analysis of B is reported; the B per-year tables were removed from FINDINGS."),
    ("2026-12-31", "A calendar year with fewer than 20 ECB reference-rate days on the data (the 2026 stub) is pooled with the previous year for the per-year clock check."),
]

# ----------------------------------------------------------------------------------------------------------------------------------------------------
# ENGINE (implementation; nothing below is part of the frozen block)
# ----------------------------------------------------------------------------------------------------------------------------------------------------
import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import bug31_clock as BC  # noqa: E402
import study38_calendar as CAL  # noqa: E402

LON = "Europe/London"
BER = "Europe/Berlin"
SERVER_PLUS = pd.Timedelta(hours=2)
SAMPLES = {"A": ("2018-01-01", "2026-01-05"), "B": ("2014-01-01", "2026-01-21"), "C": ("2022-01-13", "2026-01-21"), "C_H1": ("2019-01-01", "2026-01-21")}
ECB_CSV = os.path.join(REPO, "results", "bug31", "ecb_eurofxref_2010_2026.csv")
ECB_MIN_DAYS = 20                          # implementation detail: a calendar year with fewer ECB days than this is pooled with the previous year
F1_LOG = os.environ.get("F1_PRIVATE_DRYRUN_LOG", "D:/ai_forex_bot_f1/forward_f1/private/dryrun_fills.jsonl")
HOLIDAY_DATES_F1 = ("2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01")      # the F1 holiday server dates excluded from spread medians
STOP = {"A1": 0.25, "A2": 0.12, "B_short": 0.0060, "B_long": 0.0060, "C": None}
DIR = {"A1": +1, "A2": -1, "B_short": -1, "B_long": +1}


def sharing_dir() -> str:
    return os.environ.get("AI_FOREX_SHARING_DIR", SHARING_DIR)


def load_bars(name: str):
    """Pinned file -> Bug #31 corrected bars (index = server bar-open label), the final forming row dropped."""
    p = os.path.join(sharing_dir(), name)
    size, sha = DATA_PINS[name]
    if os.path.getsize(p) != size or hashlib.sha256(open(p, "rb").read()).hexdigest() != sha:
        raise RuntimeError(f"{name}: size or SHA-256 differs from the pin in the frozen block")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]
    df = BC.correct_clock(df, name[:6], name[7:-4])
    return bars_from(df)


def bars_from(df: pd.DataFrame):
    return SimpleNamespace(ix=df.index.values.astype("datetime64[ns]").astype(np.int64), O=df["Open"].to_numpy(), H=df["High"].to_numpy(), L=df["Low"].to_numpy(), C=df["Close"].to_numpy(), df=df)


def utc_to_server(t_utc) -> pd.Timestamp:
    """server wall clock = London wall clock + 2 hours, at that exact UTC instant."""
    return pd.Timestamp(t_utc).tz_localize("UTC").tz_convert(LON).tz_localize(None) + SERVER_PLUS


def london_to_server(t_london_naive) -> pd.Timestamp:
    return pd.Timestamp(t_london_naive) + SERVER_PLUS


def find(b, t) -> int:
    k = np.int64(pd.Timestamp(t).value)
    i = int(np.searchsorted(b.ix, k))
    return i if i < len(b.ix) and b.ix[i] == k else -1


def commission_pips(pair: str, entry: float) -> float:
    return COMMISSION_USD_PER_LOT_RT * (entry if pair in QUOTE_JPY else 1.0) / LOT_UNITS / PIP_SIZE[pair]


def simulate(b, t0, t1, d: int, stop, pair: str, spread_pts: float):
    """One trade from the open of bar t0 to the open of bar t1.  Returns (record | None, drop reason | None)."""
    if t0.date() != t1.date():
        return None, "crosses_server_midnight"
    i0, i1 = find(b, t0), find(b, t1)
    if i0 < 0 or i1 < 0 or i1 <= i0:
        return None, "missing_bar"
    entry, exit_px, why = float(b.O[i0]), float(b.O[i1]), "time"
    if stop:
        sp = entry - d * stop
        hit = (b.L[i0:i1] <= sp) if d > 0 else (b.H[i0:i1] >= sp)
        if hit.any():
            j = i0 + int(np.argmax(hit))
            exit_px = min(sp, float(b.O[j])) if d > 0 else max(sp, float(b.O[j]))
            why = "stop"
    pip = PIP_SIZE[pair]
    gross = d * (exit_px - entry) / pip
    cost = spread_pts * POINT_SIZE[pair] / pip + commission_pips(pair, entry)
    return {"entry": entry, "exit": exit_px, "gross": gross, "cost": cost, "reason": why, "t0": t0}, None


# ---- events -------------------------------------------------------------------------------------------------------------------------------------
def ts(date, hh, mm=0):
    return pd.Timestamp(dt.datetime(date.year, date.month, date.day, hh, mm))


def events_a(rule: str, days: list) -> list:
    out = []
    for D in days:
        e_utc = ts(D - dt.timedelta(days=1), 23) if rule == "A1" else ts(D, 1)
        x_utc = ts(D, 1) if rule == "A1" else ts(D, 1, 30)
        out.append({"date": D, "pair": "USDJPY", "t0": utc_to_server(e_utc), "t1": utc_to_server(x_utc), "d": DIR[rule], "leg": rule})
    return out


def london_days(first: str, last: str, skip_month_end: bool = False, skip_year_end: bool = False) -> list:
    a, z = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    me = CAL.london_month_end_days(a, z) if skip_month_end else set()
    out, d = [], a
    while d <= z:
        if CAL.is_london_business_day(d) and d not in me and not (skip_year_end and CAL.in_year_end_skip(d)):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def events_b(rule: str, days: list) -> list:
    h0, h1 = (7, 13) if rule == "B_short" else (13, 21)
    return [{"date": D, "pair": "EURUSD", "t0": london_to_server(ts(D, h0)), "t1": london_to_server(ts(D, h1)), "d": DIR[rule], "leg": rule} for D in days]


def events_c(days: list, h1_version: bool = False) -> list:
    out = []
    for D in days:
        for pair in ("EURUSD", "GBPUSD"):
            out.append({"date": D, "pair": pair, "t0": london_to_server(ts(D, 15)), "t1": london_to_server(ts(D, 16)), "d": -1, "leg": "C1"})
            out.append({"date": D, "pair": pair, "t0": london_to_server(ts(D, 16)), "t1": london_to_server(ts(D, 17, 0 if h1_version else 30)), "d": +1, "leg": "C2"})
    return out


def run_events(events: list, bars_by_pair: dict, spread_pts: dict, stop, mult_cost: float = 1.0, shift=None):
    """-> (DataFrame of trades, drop counter).  `shift` moves entry and exit of every event by a Timedelta (the same shift for both legs of C)."""
    rows, drops = [], {}
    for e in events:
        t0, t1 = e["t0"], e["t1"]
        if shift is not None:
            t0, t1 = t0 + shift, t1 + shift
        r, why = simulate(bars_by_pair[e["pair"]], t0, t1, e["d"], stop, e["pair"], spread_pts[e["pair"]])
        if r is None:
            drops[why] = drops.get(why, 0) + 1
            continue
        r.update({"date": e["date"], "pair": e["pair"], "leg": e["leg"]})
        rows.append(r)
    df = pd.DataFrame(rows)
    if len(df):
        df["net"] = df["gross"] - mult_cost * df["cost"]
    return df, drops


# ---- statistics ----------------------------------------------------------------------------------------------------------------------------------
def week_keys(dates) -> np.ndarray:
    return np.array([f"{d.isocalendar()[0]}-{d.isocalendar()[1]:02d}" for d in dates])


def boot_mean(x: np.ndarray, weeks: np.ndarray, draws: int = BOOT_DRAWS, seed: int = BOOT_SEED) -> dict:
    """One-sided recentred weekly-block bootstrap for mean > 0."""
    u, inv = np.unique(weeks, return_inverse=True)
    s, c = np.bincount(inv, weights=x), np.bincount(inv).astype(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), size=(draws, len(u)))
    m = s[idx].sum(1) / c[idx].sum(1)
    mh = float(x.mean())
    return {"mean": mh, "p": float((m - mh >= mh).mean()), "se": float(m.std(ddof=1)), "mde": float((1.6448536 + 0.8416212) * m.std(ddof=1)), "weeks": int(len(u))}


def holm(p: dict) -> dict:
    items = sorted(p.items(), key=lambda kv: kv[1])
    m, out, run = len(items), {}, 0.0
    for i, (k, v) in enumerate(items):
        run = max(run, min(1.0, (m - i) * v))
        out[k] = run
    return out


def halves(df: pd.DataFrame) -> tuple:
    d = df.sort_values(["date", "t0"]).reset_index(drop=True)
    k = math.ceil(len(d) / 2)
    return d.iloc[:k], d.iloc[k:]


def shift_grid(events: list, step_min: int, last_label_ok_min: int = None) -> list:
    """Allowed non-zero shifts (minutes): the window, first entry to last exit, stays inside ONE server day [00:00, 24:00): last exit label <= 24:00 - step."""
    first = min(e["t0"].hour * 60 + e["t0"].minute for e in events)
    last = max(e["t1"].hour * 60 + e["t1"].minute for e in events)
    lo, hi = -(first // step_min), (24 * 60 - step_min - last) // step_min
    return [k * step_min for k in range(lo, hi + 1) if k != 0]


def p95(x) -> float:
    return float(np.percentile(np.asarray(x, float), 95))


# ---- clock checks ----------------------------------------------------------------------------------------------------------------------------------
def load_ecb() -> pd.DataFrame:
    e = pd.read_csv(ECB_CSV, usecols=["Date", "USD", "JPY"]).dropna()
    e["date"] = pd.to_datetime(e["Date"]).dt.date
    e["usd"], e["jpy"] = e["USD"].astype(float), e["JPY"].astype(float)
    return e[["date", "usd", "jpy"]]


def ecb_instant_server(d: dt.date) -> pd.Timestamp:
    t = pd.Timestamp(dt.datetime(d.year, d.month, d.day, 14, 15)).tz_localize(BER).tz_convert("UTC").tz_localize(None)
    return utc_to_server(t)


def ecb_hit(b, e: pd.DataFrame, freq: str, rate_col, tol: float, shift_h: int = 0) -> tuple:
    hits = []
    for d, r in zip(e["date"], rate_col):
        t = ecb_instant_server(d).floor(freq) + pd.Timedelta(hours=shift_h)
        i = find(b, t)
        if i >= 0:
            hits.append(b.L[i] - tol <= r <= b.H[i] + tol)
    return (float(np.mean(hits)) if hits else float("nan")), len(hits)


def clock_check(b, e: pd.DataFrame, freq: str, rate_col, tol: float, min_hit: float) -> dict:
    h0, n = ecb_hit(b, e, freq, rate_col, tol, 0)
    hm, _ = ecb_hit(b, e, freq, rate_col, tol, -1)
    hp, _ = ecb_hit(b, e, freq, rate_col, tol, +1)
    return {"n": n, "hit": h0, "hit_m1h": hm, "hit_p1h": hp, "pass": bool(n > 0 and h0 >= min_hit and h0 - hm >= ECB_SHIFT_MIN_GAP and h0 - hp >= ECB_SHIFT_MIN_GAP)}


def yearly_checks(b, e: pd.DataFrame, freq: str, first_year: int, last_year: int) -> dict:
    """Per calendar year; a year with fewer than ECB_MIN_DAYS usable ECB days is pooled with the previous year."""
    out, carry = {}, None
    for y in range(first_year, last_year + 1):
        sub = e[[d.year == y for d in e["date"]]]
        if carry is not None:
            sub = pd.concat([carry, sub])
        r = clock_check(b, sub, freq, sub["usd"], ECB_TOL, ECB_MIN_HIT)
        if r["n"] < ECB_MIN_DAYS and y < last_year:
            carry = sub
            continue
        out[y] = r
        carry = None
    return out


# ---- F1 spread samples -------------------------------------------------------------------------------------------------------------------------------
def f1_usdjpy_spread() -> dict:
    """Mean of the F1 dry-run SPREAD_SAMPLE USDJPY spread (points) over the samples inside 23:00-01:30 UTC (see the block)."""
    rows = []
    if not os.path.exists(F1_LOG):
        return {"mean": float("nan"), "n": 0, "rows": rows}
    for line in open(F1_LOG, encoding="utf-8"):
        r = json.loads(line)
        if r.get("kind") != "SPREAD_SAMPLE":
            continue
        p = r["payload"]
        if p.get("symbol") != "USDJPY" or not str(p.get("label", "")).startswith("SPREAD_H0") or p.get("market_closed") or p.get("tick_valid") is False:
            continue
        srv = pd.Timestamp(p["server_time"])
        if str(srv.date()) in HOLIDAY_DATES_F1:
            continue
        try:
            utc = (srv - SERVER_PLUS).tz_localize(LON, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC").tz_localize(None)
        except Exception:
            continue
        if pd.isna(utc):
            continue
        tod = utc.hour * 60 + utc.minute
        if not (tod >= 23 * 60 or tod <= 90):
            continue
        v = p["win_mean_all"] if p.get("win_mean_all") is not None else p["spread_points"]
        rows.append({"label": p["label"], "server_time": str(srv), "utc": str(utc), "spread_points": float(v), "legacy": p.get("win_mean_all") is None})
    return {"mean": float(np.mean([r["spread_points"] for r in rows])) if rows else float("nan"), "n": len(rows), "rows": rows}
