"""Hurdle table -- DESCRIPTIVE ONLY.  No gates, no models, no trading signal; nothing is registered in
results/gate_registry.csv.

For each instrument and horizon (H4 = 4 H1 bars, D1 = 1 D1 bar, W1 = 5 D1 bars) it shows
  * the accuracy a simple directional trade needs to break even after costs,
        p_be = 0.5 + c / (2 m)        c = round-trip cost + average financing (pips), m = mean |move| (pips)
  * the same for symmetric triple-barrier trades at k x ATR (context only):  p_be = 0.5 + c / (2 k ATR)
  * how many NON-OVERLAPPING trades the data holds, how many are needed to show that accuracy is above 50%
    (80% power, 5% one-sided-style z = 1.96 + 0.84), and the smallest accuracy the data could detect.

Entry = open of the first bar of the window, exit = close of the last bar (as Studies 17/18).  Costs: Study 13a
median round-trip costs.  Financing: Study 17/14 model (lagged policy-rate differential + median G10 mark-up),
pro-rated by calendar time held.  Data: data/study17_demo/ (MetaQuotes-Demo on a second device).

Usage:  AI_FOREX_DATA_DIR=<dir> python src/hurdle_table.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

# ----------------------------------------------------------------------------- constants (descriptive) ----
HORIZONS = ("H4", "D1", "W1")
HORIZON_BARS = {"H4": 4, "D1": 1, "W1": 5}            # in bars of the trade timeframe (H1, D1, D1)
K_ATR = (1.0, 1.5, 2.0)
ATR_LEN = 14                                          # simple mean of the true range, at the horizon's timeframe
Z_ALPHA, Z_POWER = 1.96, 0.84                         # 5% significance, 80% power (as specified)
MAX_WEEK_SPAN_DAYS = 6                                # 5 D1 bars must span <= 6 calendar days (no missing week days)
FX_POOL = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD")
POOLED = "POOLED_FX"
OUT_DIR = os.path.join("results", "hurdle_table")
S18_RESULTS = os.path.join("results", "study18", "results.json")
DATA_DIR = os.environ.get("AI_FOREX_DATA_DIR", os.path.join(REPO, "data", "study17_demo"))
DATA_SOURCE = "MetaQuotes-Demo (second device), data/study17_demo/"

from study17_candlestick import (CARRY_CCY, CARRY_SIGN, FINANCING_YEAR_HOURS, INSTRUMENTS, PIP_POINTS,  # noqa: E402
                                 PIP_SIZE, RT_COST_POINTS, consec_from)


# ----------------------------------------------------------------------------- formulas ------------------
def p_breakeven(c: float, m: float) -> float:
    """Accuracy at which m*(2p-1) = c  (win and loss both of size m, cost c per trade)."""
    return 0.5 + c / (2.0 * m)


def n_needed(p_be: float) -> float:
    """Trades needed to show accuracy p_be > 50% with 80% power at 5% significance."""
    if not np.isfinite(p_be) or p_be >= 1.0:
        return float("nan")
    return (Z_ALPHA + Z_POWER) ** 2 * 0.25 / (p_be - 0.5) ** 2


def min_detectable_accuracy(n: float) -> float:
    return 0.5 + (Z_ALPHA + Z_POWER) * 0.5 / np.sqrt(n) if n > 0 else float("nan")


def nonoverlap_starts(valid: np.ndarray, length: int) -> np.ndarray:
    """Greedy left-to-right start indices of non-overlapping windows of `length` bars; valid[i] says a window may start at i."""
    out, nxt = [], 0
    for i in np.flatnonzero(valid):
        if i >= nxt:
            out.append(i)
            nxt = i + length
    return np.array(out, dtype=int)


def atr_mean(df: pd.DataFrame, since, n: int = ATR_LEN) -> float:
    """Mean over bars at/after `since` of the n-bar simple-mean true range (price units)."""
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    a = tr.rolling(n).mean()
    return float(a[a.index >= pd.Timestamp(since)].mean())


# ----------------------------------------------------------------------------- data ---------------------
def load_ohlc(ticker: str, kind: str, data_dir: str) -> pd.DataFrame:
    """Reads exactly {ticker}_{kind}.csv (no fallback to another timeframe -- Bug #26); drops the still-forming last row."""
    p = os.path.join(data_dir, f"{ticker}_{kind}.csv")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    return df[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]


def weekly_bars(d1: pd.DataFrame) -> pd.DataFrame:
    return d1.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()


def windows(h1: pd.DataFrame, d1: pd.DataFrame) -> dict:
    """Non-overlapping trade windows per horizon: DataFrame(entry_time, exit_ts, entry_open, exit_close)."""
    out = {}
    t = h1.index
    i = nonoverlap_starts(consec_from(t, 4), 4)
    out["H4"] = pd.DataFrame({"entry_time": t[i], "exit_ts": t[i + 3] + pd.Timedelta(hours=1),
                              "entry_open": h1["Open"].values[i], "exit_close": h1["Close"].values[i + 3]})
    t = d1.index
    out["D1"] = pd.DataFrame({"entry_time": t, "exit_ts": t + pd.Timedelta(days=1),
                              "entry_open": d1["Open"].values, "exit_close": d1["Close"].values})
    n = len(t)
    ok = np.zeros(n, bool)
    if n >= 5:
        ok[:n - 4] = (t[4:] - t[:n - 4]) <= pd.Timedelta(days=MAX_WEEK_SPAN_DAYS)
    i = nonoverlap_starts(ok, 5)
    out["W1"] = pd.DataFrame({"entry_time": t[i], "exit_ts": t[i + 4] + pd.Timedelta(days=1),
                              "entry_open": d1["Open"].values[i], "exit_close": d1["Close"].values[i + 4]})
    return out


def financing_pips(tr: pd.DataFrame, ticker: str, carry_sig, markup_pa: float) -> tuple:
    """(mean over long/short, paying-side) financing cost per trade in pips, pro-rated by calendar time held.
    Cost per unit = (markup - direction * carry) / 100 * years held, as a fraction of price.  Averaged over the two
    directions the carry cancels and only the mark-up remains; the paying side (the direction that pays the
    rate differential) is markup + |carry|.  NZD carry is 0 after the FRED series ended (2024-12)."""
    yrs = (tr["exit_ts"] - tr["entry_time"]).dt.total_seconds().values / 3600.0 / FINANCING_YEAR_HOURS
    carry = np.zeros(len(tr))
    ccy = CARRY_CCY.get(ticker)
    if carry_sig is not None and ccy in getattr(carry_sig, "columns", []):
        me = pd.DatetimeIndex(tr["entry_time"]).normalize() + pd.offsets.MonthEnd(0)
        carry = carry_sig[ccy].reindex(me).fillna(0.0).values * CARRY_SIGN[ticker]
    scale = tr["entry_open"].values / PIP_SIZE[ticker] / 100.0 * yrs
    return float(np.mean(markup_pa * scale)), float(np.mean((markup_pa + np.abs(carry)) * scale))


def instrument_rows(ticker: str, h1: pd.DataFrame, h4: pd.DataFrame, d1: pd.DataFrame, carry_sig, markup_pa: float,
                    cost_pips: float | None = None) -> list:
    cost = RT_COST_POINTS[ticker] / PIP_POINTS if cost_pips is None else cost_pips
    pip = PIP_SIZE[ticker]
    W = windows(h1, d1)
    atr_src = {"H4": (h4, h1.index[0]), "D1": (d1, d1.index[0]), "W1": (weekly_bars(d1), d1.index[0])}
    rows = []
    for h in HORIZONS:
        tr = W[h]
        move = (tr["exit_close"] - tr["entry_open"]).abs().values / pip
        fin, fin_pay = financing_pips(tr, ticker, carry_sig, markup_pa)
        n = len(tr)
        span = (tr["exit_ts"].max() - tr["entry_time"].min()).total_seconds() / (365.25 * 86400)
        atr = atr_mean(*atr_src[h]) / pip
        c = cost + fin
        m = float(np.mean(move))
        rows.append(dict(instrument=ticker, horizon=h, n_avail=n, span_years=span, trades_per_year=n / span,
                         cost_rt_pips=cost, fin_pips=fin, fin_pips_paying_side=fin_pay, c_pips=c, mean_move_pips=m,
                         median_move_pips=float(np.median(move)), atr_pips=atr))
    return rows


def finish(rows: list) -> pd.DataFrame:
    """Add pooled FX rows and every derived column (p_be, barriers, n_needed, years, detectability)."""
    df = pd.DataFrame(rows)
    pooled = []
    for h in HORIZONS:
        g = df[(df["horizon"] == h) & df["instrument"].isin(FX_POOL)]
        if g.empty:
            continue
        w = g["n_avail"].values / g["n_avail"].sum()
        r = dict(instrument=POOLED, horizon=h, n_avail=int(g["n_avail"].sum()), span_years=float(g["span_years"].max()),
                 trades_per_year=float(g["trades_per_year"].sum()))
        for col in ("cost_rt_pips", "fin_pips", "fin_pips_paying_side", "c_pips", "mean_move_pips", "median_move_pips", "atr_pips"):
            r[col] = float(np.sum(w * g[col].values))
        pooled.append(r)
    df = pd.concat([df, pd.DataFrame(pooled)], ignore_index=True)
    df["p_be"] = [p_breakeven(c, m) for c, m in zip(df["c_pips"], df["mean_move_pips"])]
    for k in K_ATR:
        df[f"p_be_k{k:.1f}"] = [p_breakeven(c, k * a) for c, a in zip(df["c_pips"], df["atr_pips"])]
    df["reachable"] = df["p_be"] < 1.0
    df["n_needed"] = [n_needed(p) for p in df["p_be"]]
    df["years_needed"] = df["n_needed"] / df["trades_per_year"]
    df["min_detectable_acc"] = [min_detectable_accuracy(n) for n in df["n_avail"]]
    df["detectable"] = df["reachable"] & (df["n_avail"] >= df["n_needed"])
    order = {t: i for i, t in enumerate(list(INSTRUMENTS) + [POOLED])}
    df["_o"] = df["instrument"].map(order)
    df["_h"] = df["horizon"].map({h: i for i, h in enumerate(HORIZONS)})
    return df.sort_values(["_h", "_o"]).drop(columns=["_o", "_h"]).reset_index(drop=True)


def s18_reference(path: str) -> dict:
    """Study 18 out-of-sample H4 accuracy (median seed, all test samples) per instrument; {} if not available."""
    if not os.path.exists(path):
        return {}
    o = json.load(open(path, encoding="utf-8"))
    return {t: {"cnn": o["cnn"]["acc"][t]["acc"], "xgb": o["xgb"]["acc"][t]["acc"]} for t in o["cnn"]["acc"]}


# ----------------------------------------------------------------------------- output -------------------
def reading(df: pd.DataFrame) -> str:
    """One plain-English paragraph generated from the numbers (no hand-entered figures)."""
    inst = df[df["instrument"] != POOLED]
    parts = []
    for h in HORIZONS:
        g = inst[inst["horizon"] == h]
        lo, hi = g.loc[g["p_be"].idxmin()], g.loc[g["p_be"].idxmax()]
        parts.append(f"at {h} the break-even accuracy runs from {lo['p_be']:.3f} ({lo['instrument']}) to "
                     f"{hi['p_be']:.3f} ({hi['instrument']})" + ("" if hi["reachable"] else " (above 1.0 means unreachable)"))
    n_cells, n_det = len(inst), int(inst["detectable"].sum())
    n_unreach = int((~inst["reachable"]).sum())
    n_blind = int((inst["reachable"] & (inst["min_detectable_acc"] > inst["p_be"])).sum())
    pool = df[df["instrument"] == POOLED]
    pool_txt = "; ".join(f"{r['horizon']} needs {r['n_needed']:.0f} trades against {r['n_avail']} available "
                         f"({'detectable' if r['detectable'] else 'not detectable'})" for _, r in pool.iterrows())
    return (f"After costs and financing, {'; '.join(parts)}. Of {n_cells} instrument-horizon cells, {n_det} have enough "
            f"non-overlapping trades in this data to detect their own break-even accuracy at 80% power and 5% significance, "
            f"{n_unreach} are unreachable (costs exceed the average move), and in {n_blind} reachable cells the data cannot detect "
            f"even the break-even accuracy (the smallest detectable accuracy is above it). Pooling the six FX pairs (which assumes independent "
            f"trades; pairs sharing the dollar are correlated, so this is optimistic): {pool_txt}.")


def _fmt(x, f="{:.3f}"):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f.format(x)


def make_chart(df: pd.DataFrame, path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    slots = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]     # dataviz default slots 1-7, fixed order
    ink, ink2, grid = "#191919", "#666666", "#e7e7e7"
    names = list(INSTRUMENTS) + [POOLED]
    x = np.arange(len(HORIZONS))
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True, facecolor="white")
    for ax, col, title in ((axs[0], "p_be", "Break-even accuracy (simple directional trade)"),
                           (axs[1], "min_detectable_acc", "Smallest accuracy the data could detect (80% power)")):
        ax.set_facecolor("white")
        for j, t in enumerate(names):
            g = df[df["instrument"] == t].set_index("horizon").reindex(HORIZONS)
            colr, ls = (ink2, (0, (4, 3))) if t == POOLED else (slots[j], "-")
            ax.plot(x, g[col].values, color=colr, ls=ls, lw=2, marker="o", ms=6, mec="white", mew=1.5, label=t)
        ax.axhline(0.5, color="#c2c2c2", lw=1)
        ax.set_xticks(x, HORIZONS)
        ax.set_xlim(-0.2, len(HORIZONS) - 0.8)
        ax.set_title(title, loc="left", fontsize=10.5, color=ink)
        ax.grid(axis="y", color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color("#c2c2c2")
        ax.tick_params(colors=ink2, length=0)
    lo, top = 0.495, 0.56                                  # zoom on the range where the FX lines live
    axs[0].set_ylim(lo, top)
    axs[0].set_ylabel("accuracy", color=ink2)
    off = []
    for j, t in enumerate(names):                          # points above the axis: triangle at the top edge + value
        g = df[df["instrument"] == t].set_index("horizon").reindex(HORIZONS)
        for xi, v in zip(x, g["p_be"].values):
            if np.isfinite(v) and v > top:
                axs[0].plot([xi], [top - 0.002], marker="^", ms=8, color=slots[j] if t != POOLED else ink2, clip_on=False)
                axs[0].annotate(f"{t} {v:.3f}", (xi, top - 0.002), xytext=(8, -3), textcoords="offset points", fontsize=8.5, color=ink2)
                off.append(t)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=len(names), frameon=False, fontsize=9, labelcolor=ink2)
    fig.suptitle("Hurdle table: accuracy needed vs accuracy detectable, by horizon", x=0.06, ha="left", fontsize=12, color=ink)
    if off:
        fig.text(0.06, 0.915, f"Axis zoomed to {lo:.3f}-{top:.2f}; break-evens above it ({', '.join(sorted(set(off)))}) are marked with a triangle and their value.",
                 fontsize=8.5, color=ink2)
    fig.tight_layout(rect=(0, 0.08, 1, 0.9))
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def render(df: pd.DataFrame, s18: dict, meta: dict) -> str:
    L = ["# Hurdle table (descriptive only -- no gates, no models, no trading signal)", "",
         "Auto-generated by `src/hurdle_table.py`; no hand-entered numbers. Nothing here is registered in `results/gate_registry.csv`.", "",
         f"Data: {DATA_SOURCE}; H1 from {meta['h1_start']}, D1 from {meta['d1_start']}; prices, history depth and the server UTC offset may differ "
         "from the Study 13a broker. Costs: Study 13a median round-trip costs (as Studies 17/18). Financing: Study 17/14 model, pro-rated "
         "by calendar time held (4 hours, 1 day, 5 bars = 5-7 days), median G10 mark-up charged on both sides; the policy-rate "
         "differential cancels when averaging long and short (it is shown only in the paying-side column). NZD carry is 0 after the FRED "
         "series ended (2024-12), so NZD paying-side financing is understated after that date; gold has no carry term.", "",
         "## Reading", "", reading(df), "",
         "## Definitions", "",
         "- Trade = open of the first bar to close of the last bar of a non-overlapping window (H4: 4 consecutive H1 bars; D1: one D1 bar; W1: 5 D1 bars spanning at most 6 days).",
         "- c = round-trip cost + average financing (pips); m = mean absolute move (pips); `p_be = 0.5 + c / (2 m)`; with a barrier of k x ATR, `p_be = 0.5 + c / (2 k ATR)` (ATR = mean of the 14-bar simple-mean true range on the horizon's own timeframe; context only).",
         "- `n_needed = (1.96 + 0.84)^2 * 0.25 / (p_be - 0.5)^2`; years needed = n_needed / trades per year; detectable = n_avail >= n_needed; minimum detectable accuracy = `0.5 + 2.8 * 0.5 / sqrt(n_avail)`.",
         "- Wins and losses are assumed equal in size (m), so these are break-evens for an idealised symmetric payoff. Break-evens at or above 1.0 are unreachable. 1 pip = 10 broker points (gold: 0.10).",
         f"- {POOLED}: n_avail and trades per year are summed over the six FX pairs; cost, financing, move and ATR are trade-weighted means.", "",
         "## Table", "",
         "| Instrument | Horizon | n_avail | trades/yr | cost RT | fin | c | mean move | median move | p_be | p_be k=1.0 | k=1.5 | k=2.0 | n_needed | years needed | min detectable | detectable |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in df.iterrows():
        L.append(f"| {r['instrument']} | {r['horizon']} | {r['n_avail']} | {r['trades_per_year']:.0f} | {r['cost_rt_pips']:.2f} | {r['fin_pips']:.3f} | "
                 f"{r['c_pips']:.2f} | {r['mean_move_pips']:.1f} | {r['median_move_pips']:.1f} | {_fmt(r['p_be'])} | "
                 f"{_fmt(r['p_be_k1.0'])} | {_fmt(r['p_be_k1.5'])} | {_fmt(r['p_be_k2.0'])} | {_fmt(r['n_needed'], '{:.0f}')} | "
                 f"{_fmt(r['years_needed'], '{:.1f}')} | {r['min_detectable_acc']:.3f} | {'yes' if r['detectable'] else ('UNREACHABLE' if not r['reachable'] else 'no')} |")
    L += ["", "Pips for every price column; paying-side financing and the full column set are in `hurdle_table.csv`.", "",
          "## Reference only: Study 18 out-of-sample accuracy at H4 vs the H4 break-even", ""]
    if s18:
        h4 = df[df["horizon"] == "H4"].set_index("instrument")
        L += ["Study 18 accuracy is the median-seed accuracy over all test samples (every hour, traded or not) of a 4-bar next-open target; it is not a trading result and nothing here is a gate.", "",
              "| Instrument | H4 p_be | Study 18 CNN | CNN - p_be | Study 18 XGBoost | XGB - p_be |", "|---|---|---|---|---|---|"]
        for t in INSTRUMENTS:
            if t in s18 and t in h4.index:
                p = h4.loc[t, "p_be"]
                L.append(f"| {t} | {_fmt(p)} | {s18[t]['cnn']:.4f} | {s18[t]['cnn'] - p:+.3f} | {s18[t]['xgb']:.4f} | {s18[t]['xgb'] - p:+.3f} |")
    else:
        L.append("Study 18 results not found.")
    L += ["", "![p_be and minimum detectable accuracy by horizon](hurdle_chart.png)", ""]
    return "\n".join(L)


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "hurdle_table.csv")
    if not os.path.exists(p):
        return "Hurdle table (`results/hurdle_table/FINDINGS.md`): not yet run"
    df = pd.read_csv(p)
    inst = df[df["instrument"] != POOLED]
    h4 = inst[inst["horizon"] == "H4"]
    return (f"Hurdle table (descriptive only, `results/hurdle_table/FINDINGS.md`): H4 break-even accuracy {h4['p_be'].min():.3f}-{h4['p_be'].max():.3f} "
            f"across the seven instruments; {int(inst['detectable'].sum())} of {len(inst)} instrument-horizon cells have enough non-overlapping "
            f"trades to detect their own break-even accuracy (80% power, 5%); {int((~inst['reachable']).sum())} are unreachable")


def main() -> None:
    os.chdir(REPO)
    import study17_candlestick as s17
    carry_sig, mk, _ = s17.load_financing()
    rows, meta = [], {}
    for t in INSTRUMENTS:
        h1, h4, d1 = (load_ohlc(t, k, DATA_DIR) for k in ("H1", "H4", "D1"))
        rows += instrument_rows(t, h1, h4, d1, carry_sig, mk)
        meta.setdefault("h1_start", str(h1.index[0].date()))
        meta.setdefault("d1_start", str(d1.index[0].date()))
    df = finish(rows)
    os.makedirs(OUT_DIR, exist_ok=True)
    df.to_csv(os.path.join(OUT_DIR, "hurdle_table.csv"), index=False, float_format="%.6g")
    make_chart(df, os.path.join(OUT_DIR, "hurdle_chart.png"))
    open(os.path.join(OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(df, s18_reference(S18_RESULTS), meta))
    print(reading(df))


if __name__ == "__main__":
    main()
