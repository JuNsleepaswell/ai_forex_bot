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

# IMPLEMENTATION (added after the constants were committed in c77ee30; the constants block above is frozen)
import datetime as dt  # noqa: E402
import json  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

if SRC not in sys.path:
    sys.path.insert(0, SRC)
from study15_cot import month_thirds  # noqa: E402  (shared helper, unchanged)

NY = ZoneInfo("America/New_York")
SQRT_D = np.sqrt(ANN_DAYS)
DATA_DIR = os.path.join(REPO, OUT_DIR)
AMENDMENTS: list = [       # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-16", "After the results: a report-only line was added comparing the measured signal-return correlation with the correlation implied by the "
                   "paper's reported R-squared (PAPER_R2 below, supplied by the owner and not re-verified here). It is not a gate and changes no verdict."),
]
PAPER_R2 = 0.016                    # R-squared of the predictive regression, as supplied by the owner (Gao, Han, Li & Zhou 2018); not re-verified
SERVER_SWITCH = dt.date.fromisoformat(SERVER_SWITCH_DATE)
VOL_COLS = ["0930"] + [f"09{m:02d}" for m in range(31, 60)] + ["1000"]


# --------------------------------------------------------------------------- clock mapping ---------------
def eu_dst(d: dt.date) -> bool:
    def last_sun(m):
        x = dt.date(d.year, m, 31)
        return x - dt.timedelta(days=(x.weekday() + 1) % 7)
    return last_sun(3) <= d < last_sun(10)


def server_offset_hours(d: dt.date) -> int:
    """Server clock minus UTC on the UTC date d: US-DST-following up to SERVER_SWITCH, EU-DST-following after."""
    if d <= SERVER_SWITCH:
        return 3 if dt.datetime(d.year, d.month, d.day, 12, tzinfo=NY).dst() != dt.timedelta(0) else 2
    return 3 if eu_dst(d) else 2


def et_to_server(d: dt.date, hhmm: str) -> dt.datetime:
    """Eastern wall-clock time on date d -> server-clock time (returned as a naive datetime on the server clock)."""
    h, m = int(hhmm[:2]), int(hhmm[2:]) if len(hhmm) == 4 else int(hhmm.split(":")[1])
    u = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=NY).astimezone(dt.timezone.utc)
    return (u + dt.timedelta(hours=server_offset_hours(u.date()))).replace(tzinfo=None)


# --------------------------------------------------------------------------- calendar -------------------
def load_calendar(path: str | None = None) -> pd.DataFrame:
    g = pd.read_csv(path or os.path.join(DATA_DIR, "gspc_daily.csv"), parse_dates=["Date"]).dropna(subset=["Close"])
    return g.sort_values("Date").set_index("Date")


def is_half_day(d: dt.date, trading: set) -> bool:
    if d.weekday() == 4 and d.month == 11:                       # Friday after the 4th Thursday of November
        thu = d - dt.timedelta(days=1)
        if thu.weekday() == 3 and 22 <= thu.day <= 28:
            return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3 and d in trading:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3 and d in trading:
        return True
    return False


# --------------------------------------------------------------------------- panel ------------------------
def _ok(row, k: str) -> bool:
    return (np.isfinite(row.get(f"bid_{k}", np.nan)) and np.isfinite(row.get(f"age_{k}", np.nan)) and row[f"age_{k}"] <= MAX_TICK_AGE_S)


def build_panel(daily: pd.DataFrame, cal: pd.DataFrame, sym: str) -> tuple:
    """Per-day table for one symbol and the skip log.  Returns (panel of USABLE days, skips DataFrame[date, reason])."""
    days = [d.date() for d in cal.index]
    trading = set(days)
    rows = {r["date"]: r for r in daily[daily.sym == sym].to_dict("records")}
    start, end = dt.date.fromisoformat(SAMPLE_START), dt.date.fromisoformat(SAMPLE_END)
    out, skips = [], []
    for i, d in enumerate(days):
        if d < start or d > end:
            continue
        if is_half_day(d, trading):
            skips.append((d, "half_day")); continue
        r = rows.get(d.isoformat())
        if r is None or not all(_ok(r, k) for k in ("1000", "1530", "1600")) or not np.isfinite(r.get("ask_1530", np.nan)) or not np.isfinite(r.get("ask_1600", np.nan)):
            skips.append((d, "no_ticks_or_stale")); continue
        prev = rows.get(days[i - 1].isoformat()) if i > 0 else None
        if prev is None or not _ok(prev, "1600"):
            skips.append((d, "no_previous_close")); continue
        rec = {"date": pd.Timestamp(d), "prev_close": prev["bid_1600"], "bid_1000": r["bid_1000"], "bid_e": r["bid_1530"], "ask_e": r["ask_1530"],
               "bid_x": r["bid_1600"], "ask_x": r["ask_1600"], "bid_0930": r["bid_0930"] if _ok(r, "0930") else np.nan}
        mins = [r.get(f"bid_{k}", np.nan) for k in VOL_COLS]
        ages = [r.get(f"age_{k}", np.nan) for k in VOL_COLS]
        rec["fh_vol"] = (float(np.std(np.diff(np.log(mins)), ddof=1)) if all(np.isfinite(mins)) and all(np.asarray(ages) <= MAX_TICK_AGE_S) else np.nan)
        out.append(rec)
    panel = pd.DataFrame(out)
    if len(panel):
        panel = panel.set_index("date")
        panel["r_pred"] = np.log(panel.bid_1000 / panel.prev_close)
        zero = panel.r_pred == 0
        for d in panel.index[zero]:
            skips.append((d.date(), "zero_signal"))
        panel = panel[~zero]
    sk = pd.DataFrame(skips, columns=["date", "reason"])
    return panel, sk


def add_trades(panel: pd.DataFrame, signal: str = "prev") -> pd.DataFrame:
    """direction, gross, net, cost for each usable day.  signal='prev' (the gated signal) or 'open' (09:30-10:00 return only, report-only)."""
    p = panel.copy()
    if signal == "prev":
        p["r_pred"] = np.log(p.bid_1000 / p.prev_close)
        p = p[p.r_pred != 0]
    if signal == "open":
        p = p[np.isfinite(p.bid_0930)]
        p["r_pred"] = np.log(p.bid_1000 / p.bid_0930)
        p = p[p.r_pred != 0]
    p["direction"] = np.sign(p.r_pred)
    p["path"] = np.log(p.bid_x / p.bid_e)
    p["gross"] = p.direction * p.path
    p["net"] = np.where(p.direction > 0, np.log(p.bid_x / p.ask_e), np.log(p.bid_e / p.ask_x))
    p["cost"] = p.gross - p.net
    p["spread_e_bp"] = (p.ask_e - p.bid_e) / ((p.ask_e + p.bid_e) / 2) * 1e4
    p["spread_x_bp"] = (p.ask_x - p.bid_x) / ((p.ask_x + p.bid_x) / 2) * 1e4
    return p


# --------------------------------------------------------------------------- statistics -------------------
def sharpe(r) -> float:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if len(r) < 20 or r.std(ddof=1) < 1e-14:
        return float("nan")
    return float(r.mean() / r.std(ddof=1) * SQRT_D)


def wilson(k: int, n: int, z: float = WILSON_Z) -> tuple:
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return ph, c - h, c + h


def null_sharpes(path: np.ndarray, draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> np.ndarray:
    rng = np.random.default_rng(seed)
    d = rng.choice([-1.0, 1.0], size=(draws, len(path)))
    g = d * path[None, :]
    m, s = g.mean(axis=1), g.std(axis=1, ddof=1)
    return m / s * SQRT_D


def stats(t: pd.DataFrame) -> dict:
    n = int(len(t))
    k = int((t.gross > 0).sum()) if n else 0
    ph, lo, hi = wilson(k, n)
    return {"n": n, "gross_sharpe": sharpe(t.gross) if n else float("nan"), "net_sharpe": sharpe(t.net) if n else float("nan"),
            "mean_gross_bp": float(t.gross.mean() * 1e4) if n else float("nan"), "mean_net_bp": float(t.net.mean() * 1e4) if n else float("nan"),
            "accuracy": ph, "acc_lo": lo, "acc_hi": hi}


def evaluate(t: pd.DataFrame) -> dict:
    """The five gates on the primary instrument's trades."""
    th = month_thirds(t.index, N_SUBPERIODS)
    sub = []
    for m in th:
        x = t[m]
        sub.append({"start": str(x.index.min().date()), "end": str(x.index.max().date()), "n": int(len(x)), "gross_sharpe": sharpe(x.gross), "net_sharpe": sharpe(x.net)})
    g, nt = sharpe(t.gross), sharpe(t.net)
    nul = null_sharpes(t.path.values)
    p95 = float(np.percentile(nul, GATE_S4_PERCENTILE))
    pos = sum(1 for s in sub if np.isfinite(s["gross_sharpe"]) and s["gross_sharpe"] > 0)
    gates = {"S1": {"rule": f"gross Sharpe > {GATE_S1_GROSS_SHARPE}", "value": g, "pass": bool(g > GATE_S1_GROSS_SHARPE)},
             "S2": {"rule": f"net Sharpe > {GATE_S2_NET_SHARPE}", "value": nt, "pass": bool(nt > GATE_S2_NET_SHARPE)},
             "S3": {"rule": f"gross Sharpe > 0 in >= {GATE_S3_MIN_POSITIVE_SUBPERIODS}/{N_SUBPERIODS} sub-periods", "value": pos, "pass": bool(pos >= GATE_S3_MIN_POSITIVE_SUBPERIODS)},
             "S4": {"rule": f"gross Sharpe > {GATE_S4_PERCENTILE}th pct of the random-direction null ({NULL_DRAWS} draws)", "value": g, "null_p95": p95,
                    "null_median": float(np.median(nul)), "pctile_of_strategy": float((nul < g).mean() * 100), "pass": bool(g > p95)},
             "S5": {"rule": f"net Sharpe > {GATE_S5_RECENT_NET_SHARPE} in the most recent sub-period", "value": sub[-1]["net_sharpe"],
                    "pass": bool(np.isfinite(sub[-1]["net_sharpe"]) and sub[-1]["net_sharpe"] > GATE_S5_RECENT_NET_SHARPE)}}
    failed_kill = [k for k in GATES_THAT_KILL if not gates[k]["pass"]]
    return {"gates": gates, "sub": sub, "gross_sharpe": g, "net_sharpe": nt, "killed": bool(failed_kill), "failed_closing": failed_kill,
            "all_pass": all(v["pass"] for v in gates.values()), "n_days": int(len(t))}


def decay_line(t: pd.DataFrame) -> dict:
    """Correlation of the signal r_pred with the 15:30-16:00 return, with a Fisher-z 95% interval, vs the correlation implied by the paper's R-squared."""
    r = float(np.corrcoef(t.r_pred, t.path)[0, 1])
    n = len(t)
    z, se = np.arctanh(r), 1.0 / np.sqrt(n - 3)
    lo, hi = float(np.tanh(z - 1.96 * se)), float(np.tanh(z + 1.96 * se))
    implied = float(np.sqrt(PAPER_R2))
    return {"corr": r, "lo": lo, "hi": hi, "n": int(n), "paper_r2": PAPER_R2, "paper_implied_corr": implied, "ratio": r / implied, "paper_inside_ci": bool(lo <= implied <= hi)}


def by_year(t: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for y, x in t.groupby(t.index.year):
        c = float(np.median((x.spread_e_bp + x.spread_x_bp) / 2))
        m = float(x.path.abs().mean() * 1e4)
        rows.append({"year": int(y), "n": int(len(x)), "mean_abs_bp": m, "cost_bp": c, "p_be": 0.5 + c / (2 * m) if m > 0 else float("nan"),
                     "gross_sharpe": sharpe(x.gross), "net_sharpe": sharpe(x.net)})
    return pd.DataFrame(rows)


def skip_table(cal: pd.DataFrame, panel: pd.DataFrame, skips: pd.DataFrame) -> pd.DataFrame:
    start, end = pd.Timestamp(SAMPLE_START), pd.Timestamp(SAMPLE_END)
    days = cal.index[(cal.index >= start) & (cal.index <= end)]
    df = pd.DataFrame({"year": days.year}).assign(date=days)
    out = df.groupby("year").size().rename("trading_days").to_frame()
    out["used"] = pd.Series(panel.index.year).value_counts().reindex(out.index).fillna(0).astype(int)
    for r in ("half_day", "no_ticks_or_stale", "no_previous_close", "zero_signal"):
        s = skips[skips.reason == r]
        out[r] = pd.Series(pd.to_datetime(s.date).dt.year).value_counts().reindex(out.index).fillna(0).astype(int)
    return out.reset_index()


def vol_split(t: pd.DataFrame) -> list:
    x = t[np.isfinite(t.fh_vol)]
    if len(x) < 60:
        return []
    cuts = np.percentile(x.fh_vol, [100 / 3, 200 / 3])
    b = np.where(x.fh_vol <= cuts[0], 0, np.where(x.fh_vol <= cuts[1], 1, 2))
    return [{"bucket": VOL_BUCKETS[i], **stats(x[b == i]), "vol_lo": float(x.fh_vol[b == i].min()), "vol_hi": float(x.fh_vol[b == i].max())} for i in range(3)]


def validation(daily: pd.DataFrame, cal: pd.DataFrame, shift: pd.DataFrame) -> dict:
    """Correlation of the CFD's mapped 09:30->16:00 ET log return with ^GSPC open-to-close, by period, plus the +-1 h shifted mapping."""
    rg = np.log(cal.Close / cal.Open).rename("r_g")
    sw = pd.Timestamp(SERVER_SWITCH)
    x = daily[daily.sym == PRIMARY].assign(date=lambda d: pd.to_datetime(d.date)).set_index("date").join(rg).dropna(subset=["bid_0930", "bid_1600", "r_g"])
    rc = np.log(x.bid_1600 / x.bid_0930)

    def c(a, b):
        return float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 else float("nan")
    res = {"all": {"n": int(len(x)), "corr": c(rc, x.r_g)}, "before": {"n": int((x.index <= sw).sum()), "corr": c(rc[x.index <= sw], x.r_g[x.index <= sw])},
           "after": {"n": int((x.index > sw).sum()), "corr": c(rc[x.index > sw], x.r_g[x.index > sw])}}
    s = shift.assign(date=lambda d: pd.to_datetime(d.date)).set_index("date").join(rg)
    for sh in (-1, 1):
        y = s.dropna(subset=[f"o{sh}", f"c{sh}", "r_g"])
        r = np.log(y[f"c{sh}"] / y[f"o{sh}"])
        res[f"shift{sh:+d}h"] = {"n": int(len(y)), "corr": c(r, y.r_g), "before": c(r[y.index <= sw], y.r_g[y.index <= sw]), "after": c(r[y.index > sw], y.r_g[y.index > sw])}
    res["pass"] = bool(res["before"]["corr"] >= VALIDATION_MIN_CORR and res["after"]["corr"] >= VALIDATION_MIN_CORR)
    return res


# --------------------------------------------------------------------------- run / report ----------------
def run(data_dir: str | None = None) -> dict:
    d = data_dir or DATA_DIR
    daily = pd.read_csv(os.path.join(d, "daily_prices.csv"), parse_dates=False)
    cal = load_calendar(os.path.join(d, "gspc_daily.csv"))
    shift = pd.read_csv(os.path.join(d, "validation_shift.csv"))
    res = {"validation": validation(daily, cal, shift), "instruments": {}}
    trades = {}
    for sym in INSTRUMENTS:
        panel, sk = build_panel(daily, cal, sym)
        t = add_trades(panel, "prev")
        trades[sym] = t
        res["instruments"][sym] = {"stats": stats(t), "by_year": by_year(t).to_dict("records"), "skips": skip_table(cal, panel, sk).to_dict("records"),
                                   "first_day": str(t.index.min().date()) if len(t) else None, "last_day": str(t.index.max().date()) if len(t) else None,
                                   "descriptive_only": sym in DESCRIPTIVE_ONLY}
        o = add_trades(panel, "open")
        res["instruments"][sym]["open_only_signal"] = stats(o)
        if sym == PRIMARY:
            res["instruments"][sym]["vol_split"] = vol_split(t)
    res["gates"] = evaluate(trades[PRIMARY])
    res["decay"] = decay_line(trades[PRIMARY])
    return res, trades


def _f(x, f="{:+.3f}"):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f.format(x)


def render(r: dict) -> str:
    g = r["gates"]
    v = r["validation"]
    L = ["# Study 22 -- intraday momentum in US index CFDs (ONE SCREEN)", "",
         "Auto-generated by `src/study22_intraday_mom.py`; no hand-entered numbers. Gates were committed in `c77ee30` before any signal or trade return was computed. "
         "Hypothesis: the return from the previous 16:00 ET close to 10:00 ET predicts the 15:30-16:00 ET return (Gao, Han, Li & Zhou 2018; Baltussen et al. 2021).", "",
         "## Verdict", "", (f"**KILLED -- closing-rule gate(s) failed: {', '.join(g['failed_closing'])}. Nothing further will be built.**" if g["killed"] else
                           ("All five gates pass; nothing further is built until the owner decides on a full study." if g["all_pass"] else
                            f"Not killed by the closing rule (S1, S4, S5 pass); failed: {', '.join(k for k, x in g['gates'].items() if not x['pass'])}.")), "",
         f"Instrument: {PRIMARY}, {g['n_days']} usable days, {r['instruments'][PRIMARY]['first_day']} .. {r['instruments'][PRIMARY]['last_day']}.", "",
         "| Gate | Rule | Result |", "|---|---|---|"]
    for k in GATES:
        x = g["gates"][k]
        extra = ""
        if k == "S4":
            extra = f" (null p95 {_f(x['null_p95'])}, null median {_f(x['null_median'])}, strategy at the {x['pctile_of_strategy']:.1f}th pct)"
        val = f"{x['value']}" if k == "S3" else _f(x["value"])
        L.append(f"| {k} | {x['rule']} | **{'PASS' if x['pass'] else 'FAIL'}** ({val}){extra} |")
    L += ["", "## Sub-periods (equal thirds by calendar month)", "", "| Sub-period | days | Gross Sharpe | Net Sharpe |", "|---|---|---|---|"]
    for s in g["sub"]:
        L.append(f"| {s['start']} .. {s['end']} | {s['n']} | {_f(s['gross_sharpe'])} | {_f(s['net_sharpe'])} |")
    p = r["instruments"][PRIMARY]["stats"]
    L += ["", f"Mean gross {_f(p['mean_gross_bp'], '{:+.2f}')} bp, mean net {_f(p['mean_net_bp'], '{:+.2f}')} bp per trade. "
          f"Full-sample gross Sharpe {_f(p['gross_sharpe'])}, net {_f(p['net_sharpe'])}.", "",
          "## Mapping validation (report-only; the requirement was met before the gates were committed)", "",
          f"Correlation of the CFD's mapped {T_OPEN}->{T_EXIT} ET log return with the ^GSPC open-to-close log return (requirement >= {VALIDATION_MIN_CORR} in both periods: "
          f"**{'PASS' if v['pass'] else 'FAIL'}**).", "", "| Mapping | n | all | before " + SERVER_SWITCH_DATE + " | after |", "|---|---|---|---|---|",
          f"| as used | {v['all']['n']} | {_f(v['all']['corr'], '{:.4f}')} | {_f(v['before']['corr'], '{:.4f}')} (n={v['before']['n']}) | {_f(v['after']['corr'], '{:.4f}')} (n={v['after']['n']}) |"]
    for sh in (-1, 1):
        x = v[f"shift{sh:+d}h"]
        L.append(f"| shifted {sh:+d} h | {x['n']} | {_f(x['corr'], '{:.4f}')} | {_f(x['before'], '{:.4f}')} | {_f(x['after'], '{:.4f}')} |")
    dc = r["decay"]
    L += ["", f"**Post-publication decay (report-only):** the correlation between the signal (previous close to 10:00 ET return) and the 15:30-16:00 ET return is "
          f"{dc['corr']:+.3f} (95% interval {dc['lo']:+.3f} .. {dc['hi']:+.3f}, n={dc['n']}), against {dc['paper_implied_corr']:.3f} implied by the paper's R-squared of "
          f"{dc['paper_r2']:.3f} (sqrt; R-squared as supplied by the owner, not re-verified): {dc['ratio']:.0%} of the paper's level, "
          f"{'inside' if dc['paper_inside_ci'] else 'outside'} our interval. That is consistent with decay after publication, but also with a different instrument (a CFD, not SPY), "
          "sample and time mapping; it does not by itself establish decay.", "", "## Report-only: all instruments", "", "| Instrument | days | gross Sharpe | net Sharpe | mean gross bp | mean net bp | direction accuracy (Wilson 95%) | 09:30-10:00 signal: gross / net Sharpe (n) |", "|---|---|---|---|---|---|---|---|"]
    for s, x in r["instruments"].items():
        st, o = x["stats"], x["open_only_signal"]
        tag = " (descriptive only, short sample)" if x["descriptive_only"] else ("" if s == PRIMARY else " (sibling, report-only)")
        L.append(f"| {s}{tag} | {st['n']} | {_f(st['gross_sharpe'])} | {_f(st['net_sharpe'])} | {_f(st['mean_gross_bp'], '{:+.2f}')} | {_f(st['mean_net_bp'], '{:+.2f}')} | "
                 f"{_f(st['accuracy'], '{:.3f}')} [{_f(st['acc_lo'], '{:.3f}')}, {_f(st['acc_hi'], '{:.3f}')}] | {_f(o['gross_sharpe'])} / {_f(o['net_sharpe'])} ({o['n']}) |")
    L += ["", "## Report-only: results by first-half-hour volatility (US500)", "",
          "Realised volatility of 1-minute bid log returns from 09:30 to 10:00 ET; tercile cut points from the full-sample distribution.", "",
          "| First-half-hour volatility | days | gross Sharpe | net Sharpe | accuracy |", "|---|---|---|---|---|"]
    for b in r["instruments"][PRIMARY].get("vol_split", []):
        L.append(f"| {b['bucket']} ({b['vol_lo']:.2e} .. {b['vol_hi']:.2e}) | {b['n']} | {_f(b['gross_sharpe'])} | {_f(b['net_sharpe'])} | {_f(b['accuracy'], '{:.3f}')} |")
    L += ["", "## Report-only: by year, US500 (the break-even accuracy uses that year's measured spread, as in the hurdle table)", "",
          "| Year | days | mean abs 15:30-16:00 return (bp) | measured round-trip cost (bp) | break-even accuracy | gross Sharpe | net Sharpe |", "|---|---|---|---|---|---|---|"]
    for y in r["instruments"][PRIMARY]["by_year"]:
        L.append(f"| {y['year']} | {y['n']} | {_f(y['mean_abs_bp'], '{:.2f}')} | {_f(y['cost_bp'], '{:.2f}')} | {_f(y['p_be'], '{:.3f}')} | {_f(y['gross_sharpe'])} | {_f(y['net_sharpe'])} |")
    L += ["", "Cost = median over days of the mean of the entry and exit spreads, in bp of the mid; p_be = 0.5 + c / (2 m).", "",
          "## Skipped days per year, US500", "", "| Year | trading days | used | half-day | no ticks / stale (>60 s) | no previous close | zero signal |", "|---|---|---|---|---|---|---|"]
    for y in r["instruments"][PRIMARY]["skips"]:
        L.append(f"| {y['year']} | {y['trading_days']} | {y['used']} | {y['half_day']} | {y['no_ticks_or_stale']} | {y['no_previous_close']} | {y['zero_signal']} |")
    L += ["", "## Limits", "",
          "- A single index CFD on a demo server: prices are the server's quotes, not the cash index; the mapping check above bounds how well they track the S&P 500 cash session.",
          "- Fills are taken at the quoted bid/ask of the last tick; no latency or market impact is modelled.",
          "- The Sharpe uses one unit-notional trade per usable day; skipped days are absent, not zero.",
          "- Sibling and volatility-split results are report-only; USTEC has under 4.5 years of tick history and is descriptive only.", "",
          "## Amendments", ""]
    L += [f"- {d}: {t}" for d, t in AMENDMENTS] or ["- none"]
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 22 (intraday momentum in US index CFDs, one screen): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    g = r["gates"]
    gs = ", ".join(f"{k} {'PASS' if g['gates'][k]['pass'] else 'FAIL'}" for k in GATES)
    return (f"Study 22 (intraday momentum in US index CFDs, one screen, `{OUT_DIR}/FINDINGS.md`): gross Sharpe {g['gross_sharpe']:+.3f}, net {g['net_sharpe']:+.3f}; "
            f"{gs} -- {'idea KILLED' if g['killed'] else 'not killed'}")


def main() -> None:
    r, trades = run()
    os.makedirs(DATA_DIR, exist_ok=True)
    for s, t in trades.items():
        t.reset_index().to_csv(os.path.join(DATA_DIR, f"trades_{s}.csv"), index=False)
    json.dump(r, open(os.path.join(DATA_DIR, "results.json"), "w", encoding="utf-8"), indent=1, default=float)
    open(os.path.join(DATA_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(r))
    print(readme_status(REPO))


if __name__ == "__main__":
    main()
