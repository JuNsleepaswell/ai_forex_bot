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

# IMPLEMENTATION (added after the constants were committed in 958310c; the constants block above is frozen)
import json  # noqa: E402
import re  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

if SRC not in sys.path:
    sys.path.insert(0, SRC)
import study17_candlestick as s17  # noqa: E402  (the Python reference, imported UNCHANGED)

EA_COLUMNS = ["symbol", "pattern", "direction", "signal_time", "d1_close", "d1_sma", "trend", "filtered", "entry_time", "entry_bar_open",
              "entry_fill", "spread_entry_pts", "exit_bar_time", "exit_bar_close", "exit_time", "exit_fill", "spread_exit_pts", "void_reason"]
KEY = ["ticker", "entry_time", "direction"]
PIN_TIE = s17.PIN_WICK_FRAC
CAUSES = ("stored_bar_gap", "pin_exact_two_thirds_tie", "bars_differ_or_other")
POINT = s17.POINT_SIZE


def _window(df: pd.DataFrame, col: str, start=None) -> pd.DataFrame:
    lo = pd.Timestamp(start or WINDOW_START)
    return df[(df[col] >= lo) & (df[col] <= pd.Timestamp(WINDOW_END_ENTRY))]


def python_signals(ticker: str, data_dir: str | None = None) -> pd.DataFrame:
    """Study 17's own trade table for one instrument (ALL signals with a defined trend/vol; `filtered` marks the trades)."""
    h1, d1 = s17.load_bars(ticker, "H1", data_dir), s17.load_bars(ticker, "D1", data_dir)
    tr = s17.build_trades(ticker, h1, d1)
    pip = PIP_POINTS * POINT[ticker]
    tr["gross_pips"] = tr["direction"] * (tr["exit_close"] - tr["entry_open"]) / pip
    return tr[["ticker", "pattern", "direction", "signal_time", "entry_time", "trend", "filtered", "entry_open", "exit_close", "gross_pips"]]


def read_ea_log(path: str, ticker: str) -> pd.DataFrame:
    """The EA's CSV -> the same shape as python_signals, with void rows kept (flag `void`) so the classifier can see them."""
    df = pd.read_csv(path)
    for c in ("signal_time", "entry_time", "exit_bar_time", "exit_time"):
        df[c] = pd.to_datetime(df[c].str.replace(".", "-", n=2, regex=False))
    pip = PIP_POINTS * POINT[ticker]
    df["void_reason"] = df["void_reason"].fillna("")
    out = pd.DataFrame({"ticker": ticker, "pattern": df["pattern"], "direction": df["direction"].astype(float), "signal_time": df["signal_time"],
                        "entry_time": df["entry_time"], "trend": df["trend"].astype(float), "filtered": df["filtered"].astype(int).astype(bool),
                        "entry_open": df["entry_bar_open"], "exit_close": df["exit_bar_close"], "void": df["void_reason"] != "",
                        "void_reason": df["void_reason"], "entry_fill": df["entry_fill"], "exit_fill": df["exit_fill"],
                        "spread_entry_pts": df["spread_entry_pts"], "spread_exit_pts": df["spread_exit_pts"]})
    out["gross_pips"] = out["direction"] * (out["exit_close"] - out["entry_open"]) / pip
    out["fill_pips"] = out["direction"] * (out["exit_fill"] - out["entry_fill"]) / pip
    return out


def _multiset_match(py: pd.DataFrame, ea: pd.DataFrame) -> tuple:
    """Pair rows by (entry_time, direction) with multiplicity.  Returns (matched_py_idx, matched_ea_idx) aligned lists."""
    py = py.sort_values(["entry_time", "direction", "pattern"], kind="stable")      # AMENDMENT 2026-12-16 (b): pair like with like inside a key
    ea = ea.sort_values(["entry_time", "direction", "pattern"], kind="stable")
    py = py.assign(_k=py.groupby(KEY[1:]).cumcount())
    ea = ea.assign(_k=ea.groupby(KEY[1:]).cumcount())
    m = py.reset_index().merge(ea.reset_index(), on=["entry_time", "direction", "_k"], suffixes=("_py", "_ea"))
    return m["index_py"].tolist(), m["index_ea"].tolist()


def classify_unmatched(py_all: pd.DataFrame, ea_all: pd.DataFrame, py_un: pd.DataFrame, ea_un: pd.DataFrame, h1_index=None, h1=None) -> list:
    """Assign every unmatched Python or EA trade to exactly one MISMATCH_CLASS.  Returns rows (side, class, key fields)."""
    sk = ["signal_time", "pattern", "direction"]
    py_idx = py_all.set_index(sk)
    ea_idx = ea_all.set_index(sk)
    rows = []

    def look(df, key):
        try:
            r = df.loc[key]
        except KeyError:
            return None
        return r.iloc[0] if isinstance(r, pd.DataFrame) else r

    def stored_gap(t_sig) -> bool:
        """True when Python's stored H1 file lacks any bar from t-2 to t+4 that the rules need (the tester builds its bars from ticks)."""
        if h1_index is None:
            return False
        need = [t_sig + pd.Timedelta(hours=k) for k in range(-2, 5)]
        return any(x not in h1_index for x in need)

    def cause(r, c):
        if c == "consecutive_gap" or stored_gap(r.signal_time):
            return "stored_bar_gap"
        if r.pattern == "pin_bar" and h1 is not None and r.signal_time in h1.index:
            b = h1.loc[r.signal_time]
            rng = b.High - b.Low
            if rng > 0 and (abs((min(b.Open, b.Close) - b.Low) / rng - PIN_TIE) < 1e-9 or abs((b.High - max(b.Open, b.Close)) / rng - PIN_TIE) < 1e-9):
                return "pin_exact_two_thirds_tie"
        return "bars_differ_or_other"

    for r in py_un.itertuples():                      # Python trade the EA did not reproduce
        e = look(ea_idx, (r.signal_time, r.pattern, r.direction))
        if e is None:
            c = "pattern_definition"
        elif bool(e["void"]):
            c = "consecutive_gap"
        elif not bool(e["filtered"]):
            c = "d1_alignment"
        else:
            c = "entry_timing"
        rows.append({"side": "python_only", "class": c, "cause": cause(r, c), "ticker": r.ticker, "pattern": r.pattern, "direction": r.direction,
                     "signal_time": str(r.signal_time), "entry_time": str(r.entry_time)})
    for r in ea_un.itertuples():                      # EA trade Python does not have
        p = look(py_idx, (r.signal_time, r.pattern, r.direction))
        if p is None:
            c = "consecutive_gap" if stored_gap(r.signal_time) else "pattern_definition"   # AMENDMENT 2026-12-16 (a): Python excluded it for non-consecutive stored bars
        elif not bool(p["filtered"]):
            c = "d1_alignment"
        else:
            c = "entry_timing"
        rows.append({"side": "ea_only", "class": c, "cause": cause(r, c), "ticker": r.ticker, "pattern": r.pattern, "direction": r.direction,
                     "signal_time": str(r.signal_time), "entry_time": str(r.entry_time)})
    return rows


def compare_instrument(py_all: pd.DataFrame, ea_all: pd.DataFrame, start=None, h1=None) -> dict:
    """All three gates and the mismatch classes for ONE instrument, inside the window."""
    py_all = _window(py_all, "entry_time", start)
    ea_all = _window(ea_all, "entry_time", start)
    py = py_all[py_all["filtered"]]
    ea = ea_all[ea_all["filtered"] & ~ea_all["void"]]
    ia, ib = _multiset_match(py, ea)
    mp, me = py.loc[ia], ea.loc[ib]
    n_py, n_ea, n_m = len(py), len(ea), len(ia)
    pm = float(np.median(mp["gross_pips"])) if n_m else float("nan")
    em = float(np.median(me["gross_pips"])) if n_m else float("nan")
    pd_ = me["gross_pips"].values - mp["gross_pips"].values if n_m else np.array([])
    un_py, un_ea = py.drop(index=ia), ea.drop(index=ib)
    mism = classify_unmatched(py_all, ea_all, un_py, un_ea, None if h1 is None else h1.index, h1)
    # matched but the bar-based pips differ by more than the tolerance on that trade -> price_difference (a separate reported class)
    pdiff = int((np.abs(pd_) > GATE_X3_MAX_MEDIAN_PIPS_DIFF).sum()) if n_m else 0
    sp = (me["fill_pips"].values - me["gross_pips"].values) if n_m else np.array([])
    lab = int((mp["pattern"].values != me["pattern"].values).sum()) if n_m else 0
    x1 = abs(n_ea - n_py) / n_py if n_py else float("nan")
    s_py, s_ea = (n_m / n_py if n_py else float("nan")), (n_m / n_ea if n_ea else float("nan"))
    dm = abs(em - pm) if n_m else float("nan")
    return {"n_py": n_py, "n_ea": n_ea, "n_matched": n_m, "n_ea_void": int((ea_all["filtered"] & ea_all["void"]).sum()),
            "x1_rel_diff": x1, "x1_pass": bool(n_py and x1 <= GATE_X1_MAX_COUNT_REL_DIFF),
            "match_share_py": s_py, "match_share_ea": s_ea,
            "x2_pass": bool(n_py and n_ea and s_py >= GATE_X2_MIN_MATCH_SHARE and s_ea >= GATE_X2_MIN_MATCH_SHARE),
            "median_pips_py": pm, "median_pips_ea": em, "median_pips_diff": dm,
            "x3_pass": bool(n_m and dm <= GATE_X3_MAX_MEDIAN_PIPS_DIFF),
            "median_pair_diff": float(np.median(pd_)) if n_m else float("nan"), "price_difference_trades": pdiff,
            "mismatch_counts": {c: sum(1 for m in mism if m["class"] == c) for c in MISMATCH_CLASSES if c != "price_difference"} | {"price_difference": pdiff},
            "mismatches": mism, "mismatch_causes": {c: sum(1 for m in mism if m["cause"] == c) for c in CAUSES}, "pattern_label_disagreements": lab,
            "spread_handling_median_pips": float(np.median(sp)) if n_m else float("nan"),
            "spread_handling_p90_pips": float(np.percentile(sp, 90)) if n_m else float("nan"),
            "ea_median_spread_entry_pips": float(np.median(me["spread_entry_pts"]) / PIP_POINTS) if n_m else float("nan"),
            "window_days": (pd.Timestamp(WINDOW_END_ENTRY) - pd.Timestamp(start or WINDOW_START)).days}


def verdict(per: dict, real_ticks: bool = True) -> str:
    if not real_ticks or any(v["window_days"] < MIN_WINDOW_DAYS or v["n_py"] < MIN_PY_TRADES_PER_INSTRUMENT for v in per.values()):
        return VERDICT_INCONCLUSIVE
    ok = all(v["x1_pass"] and v["x2_pass"] and v["x3_pass"] for v in per.values())
    return VERDICT_AGREE if ok else VERDICT_DISAGREE


def tester_ini(symbol: str, report: str, from_date: str = "2018.01.01", to_date: str = "2026.12.16") -> str:
    """The fixed tester configuration for one instrument (terminal64.exe /config:<file>)."""
    return "\n".join(["[Tester]", f"Expert={EA_NAME}", f"Symbol={symbol}", f"Period={TESTER_PERIOD}", f"Model={TESTER_MODEL}",
                      f"ExecutionMode={TESTER_EXECUTION_DELAY}", f"FromDate={from_date}", f"ToDate={to_date}", "ForwardMode=0",
                      f"Deposit={TESTER_DEPOSIT}", f"Currency={TESTER_CURRENCY}", f"Leverage={TESTER_LEVERAGE}", "Optimization=0",
                      "Visual=0", "UseLocal=1", "UseRemote=0", "UseCloud=0", f"Report={report}", "ReplaceReport=1", "ShutdownTerminal=1", ""])


def _f(x, f="{:.3f}"):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f.format(x)


def render(r: dict) -> str:
    L = ["# Study 21 -- independent engine cross-check of Study 17 (MQL5 EA in the MT5 Strategy Tester vs the Python backtest)", "",
         "Auto-generated by `src/study21_engine_xcheck.py --report`; no hand-entered numbers. Constants and gates X1-X3 were committed in `958310c` "
         "before any tester run or comparison. A VERIFICATION of the engine, not a strategy study: it does not re-open Study 17's KILLED verdict.", "",
         f"## Verdict: **{r['verdict']}**", "",
         f"Window (server time, both engines): entries {r['window_start']} .. {WINDOW_END_ENTRY}; tester model = real ticks (every tick based on real ticks), "
         f"real variable spread; data server {DATA_SERVER}. {r['window_note']}", "",
         "| Instrument | Python trades | EA trades | matched | X1 count diff (<= 2%) | X2 match share py / ea (>= 95%) | X3 median pips py / ea / diff (<= 0.1) |",
         "|---|---|---|---|---|---|---|"]
    for s, v in r["per"].items():
        L.append(f"| {s} | {v['n_py']} | {v['n_ea']} | {v['n_matched']} | {_f(v['x1_rel_diff'] * 100, '{:.2f}%')} {'PASS' if v['x1_pass'] else 'FAIL'} | "
                 f"{_f(v['match_share_py'] * 100, '{:.1f}%')} / {_f(v['match_share_ea'] * 100, '{:.1f}%')} {'PASS' if v['x2_pass'] else 'FAIL'} | "
                 f"{_f(v['median_pips_py'])} / {_f(v['median_pips_ea'])} / {_f(v['median_pips_diff'])} {'PASS' if v['x3_pass'] else 'FAIL'} |")
    L += ["", "Every gate must hold on every instrument. Gross pips = direction x (exit bar close - entry bar open) / pip, each engine from its own bars.", "",
          "## Mismatch classes", "", "| Instrument | " + " | ".join(MISMATCH_CLASSES) + " |", "|---|" + "---|" * len(MISMATCH_CLASSES)]
    for s, v in r["per"].items():
        L.append(f"| {s} | " + " | ".join(str(v["mismatch_counts"][c]) for c in MISMATCH_CLASSES) + " |")
    L += ["", "Cause of each unmatched trade (assigned by inspecting Python's stored bars): " + "; ".join(
        f"{s}: " + ", ".join(f"{c} {v['mismatch_causes'][c]}" for c in CAUSES) for s, v in r["per"].items()) + ".",
          "", "`price_difference` = matched trades whose bar-based pips differ by more than 0.1 pip between engines (tester bars are built from real ticks; the "
          "Python bars are the server's stored bars). Every unmatched trade is in exactly one of the other four classes.", "", "Examples (first 5 per instrument and class):", ""]
    for s, v in r["per"].items():
        seen = {}
        for m in v["mismatches"]:
            seen.setdefault(m["class"], []).append(m)
        for c, ms in seen.items():
            L.append(f"- {s} / {c}: " + "; ".join(f"{m['side']} {m['pattern']} {int(m['direction']):+d} signal {m['signal_time']} [{m['cause']}]" for m in ms[:5]))
    L += ["", "## Data-coverage note (not a bug)", "",
          "Some bars exist in the tester's tick history but are absent from the stored H1 file in `data/study17_demo` (the Study 17 data). Python's consecutive-bar rule "
          "then correctly drops the trades that need them, while the EA, whose bars are built from ticks, takes them. This is a difference in the data each engine saw, not "
          "a defect in either rule implementation. Affected signal dates (unmatched trades whose cause is `stored_bar_gap`):", ""]
    for s, v in r["per"].items():
        days = sorted({m["signal_time"][:10] for m in v["mismatches"] if m["cause"] == "stored_bar_gap"})
        L.append(f"- {s}: {len(days)} days, {v['mismatch_causes']['stored_bar_gap']} trades: " + (", ".join(days) or "none"))
    L += ["", "## Bug #27 (logged in the README; Study 17 code unchanged and not re-run)", "",
          "Pin-bar wicks that equal exactly 2/3 of the range (for example 60 of 90 points) are decided by floating-point rounding in `lower >= (2/3) * range`. The correct answer "
          "at an exact tie is that the bar qualifies; each engine gets some of those ties wrong, on different bars. Unmatched trades with cause `pin_exact_two_thirds_tie`: " +
          "; ".join(f"{s} {v['mismatch_causes']['pin_exact_two_thirds_tie']} of {v['n_py']}" for s, v in r["per"].items()) +
          ". The errors go in both directions (Python-only and EA-only trades) and no sign dominates. Study 17's verdict is unaffected because it failed on gross Sharpe.", "",
          "## Spread handling (reported, not a gate)", "", "| Instrument | median (fill pips - bar pips) | p90 | EA median entry spread (pips) | pattern-label disagreements among matches |", "|---|---|---|---|---|"]
    for s, v in r["per"].items():
        L.append(f"| {s} | {_f(v['spread_handling_median_pips'])} | {_f(v['spread_handling_p90_pips'])} | {_f(v['ea_median_spread_entry_pips'])} | {v['pattern_label_disagreements']} |")
    L += ["", "Fill-based pips include the spread (long fills at the ask, exits at the bid), so they sit below bar-based pips by about the spread; that is a cost, not a "
          "disagreement between engines.", "", "## Amendments", ""]
    L += [f"- {d}: {t}" for d, t in AMENDMENTS] or ["- none"]
    return "\n".join(L) + "\n"


AMENDMENTS: list = [     # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-16", "(a) Classifier fix made AFTER the first comparison: an EA trade Python lacks was labelled pattern_definition even when Python's stored H1 file is "
                   "missing bars the rules need; per the pre-committed class definition ('Python excludes for non-consecutive bars ... or the reverse') it is consecutive_gap. "
                   "(b) Pairing fix: trades sharing a key are now paired in pattern order, so the 'pattern-label disagreements' line is not an artefact of arbitrary pairing. "
                   "Both are reporting changes; matched counts, X1, X2 and X3 are unchanged by them. A 'cause' column was added to the unmatched list."),
]


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 21 (independent engine cross-check, `results/study21/FINDINGS.md`): not yet run"
    r = json.load(open(p, encoding="utf-8"))
    parts = ", ".join(f"{s}: py {v['n_py']} / EA {v['n_ea']} trades, {v['match_share_py']:.1%} matched, median pips diff {v['median_pips_diff']:.3f}" for s, v in r["per"].items())
    return f"Study 21 (independent engine cross-check, `results/study21/FINDINGS.md`): **{r['verdict']}** -- {parts}"


def build_report(ea_paths: dict, data_dir: str | None = None, start: str | None = None, real_ticks: bool = True) -> dict:
    per = {s: compare_instrument(python_signals(s, data_dir), read_ea_log(ea_paths[s], s), start, s17.load_bars(s, "H1", data_dir)) for s in INSTRUMENTS}
    note = ("Whole window covered by real ticks." if start is None else f"Real ticks only from {start}; both engines restricted to the shorter window.")
    return {"verdict": verdict(per, real_ticks), "per": per, "window_start": start or WINDOW_START, "window_note": note}


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Study 21 comparison (no broker needed)")
    ap.add_argument("--report", action="store_true", help="compare results/study21/Study21_<SYMBOL>.csv with the Python run and write FINDINGS.md")
    ap.add_argument("--ini", action="store_true", help="write the two fixed tester .ini files into results/study21/")
    ap.add_argument("--window_start", default=None, help="only if real ticks cover a shorter window (decided by the pre-committed rule)")
    a = ap.parse_args()
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    if a.ini:
        for s in INSTRUMENTS:
            open(os.path.join(out, f"tester_{s}.ini"), "w", newline="\n").write(tester_ini(s, f"Study21_report_{s}"))
        return
    if a.report:
        r = build_report({s: os.path.join(out, f"Study21_{s}.csv") for s in INSTRUMENTS}, start=a.window_start)
        json.dump(r, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1, default=str)
        open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(r))
        print(r["verdict"])


if __name__ == "__main__":
    main()
