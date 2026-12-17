#!/usr/bin/env python3
"""
crypto_hurdle.py -- descriptive hurdle table for BTCUSDT and ETHUSDT (no gates, no models, no trading signal; NOT counted in the gate tally).

Question: what directional accuracy would a model need just to break even after Malaysian-exchange costs, at each holding horizon (1h, 4h, 1d, 1w)?
Data: Binance official public data (data.binance.vision) via the Study 30 loader (checksums, timestamp units, ordering, duplicates, OHLC sanity; gaps logged, never filled).
4h bars are built from 1h (UTC-aligned: 00,04,...,20); 1w bars from 1d (Monday 00:00 UTC start).  An incomplete resampled bar (any source bar missing) is DROPPED and counted, never filled.

Per horizon: r = simple close-to-close return over one bar (only between ADJACENT bars; a return never spans a missing bar).  m = mean |r|.
Round-trip cost c in {CHEAP 0.40%, BASE 1.00%, STRESS 2.00%} (2 x the per-side costs of Study 30).  Break-even accuracy p_be = 0.5 + c / (2 m); p_be >= 1 is "impossible".
Samples to detect p_be vs 0.5 (80% power, 5% two-sided): n = 2.8^2 * 0.25 / (p_be - 0.5)^2, converted to calendar years of bars at that horizon.
Reference (report-only): 50.9% = the best pooled out-of-sample accuracy in the forex studies (18/29); cells with p_be <= 55% are flagged "potentially reachable".
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study30_data as sd  # noqa: E402

ASSETS = ("BTCUSDT", "ETHUSDT")
HORIZONS = ("1h", "4h", "1d", "1w")
BARS_PER_YEAR = {"1h": 8760.0, "4h": 2190.0, "1d": 365.0, "1w": 365.0 / 7.0}
STEP = {"1h": pd.Timedelta(hours=1), "4h": pd.Timedelta(hours=4), "1d": pd.Timedelta(days=1), "1w": pd.Timedelta(days=7)}
ROUND_TRIP = {"CHEAP": 0.0040, "BASE": 0.0100, "STRESS": 0.0200}      # 2 x 0.20%, 2 x 0.50%, 2 x 1.00% per side (Study 30)
Z_SUM = 2.8                                                            # (z_{0.975} + z_{0.80})^2 ~ 2.8^2
REF_ACC = 0.509                                                        # best pooled OOS accuracy, forex Studies 18/29
REACH_MAX = 0.55
FIRST_MONTH, LAST_MONTH, DATA_END = "2017-08", "2026-11", "2026-11-30 23:59:59"
RAW_DIR = os.environ.get("AI_FOREX_CRYPTO_RAW", sd.RAW_DIR)      # raw files are git-ignored; the env var lets worktrees share one download
OUT_DIR = "results/crypto_hurdle"
MIN_BARS_YEAR = 30                                                     # a calendar year with fewer return bars than this is shown but marked thin


# ---- loading ----------------------------------------------------------------------------------------------------------------------------------------------
def find_gaps_step(idx: pd.DatetimeIndex, step: pd.Timedelta) -> pd.DataFrame:
    """Runs of missing bars on a regular grid with the given step: start, end, n_missing.  Nothing is filled."""
    if len(idx) < 2:
        return pd.DataFrame(columns=["start", "end", "n_missing"])
    full = pd.date_range(idx.min(), idx.max(), freq=step)
    miss = full.difference(idx)
    if len(miss) == 0:
        return pd.DataFrame(columns=["start", "end", "n_missing"])
    runs, s, p = [], miss[0], miss[0]
    for x in miss[1:]:
        if x - p != step:
            runs.append((s, p, int((p - s) / step) + 1))
            s = x
        p = x
    runs.append((s, p, int((p - s) / step) + 1))
    return pd.DataFrame(runs, columns=["start", "end", "n_missing"])


def drop_empty_bars(df: pd.DataFrame) -> tuple:
    """Exchange-downtime bars: volume 0 with open = high = low = close (the last price carried forward).  Dropped and logged (they behave as gaps, nothing is filled).
    Any OTHER volume <= 0 bar is left in place so the OHLC/volume sanity check still fails loudly."""
    flat = (df["volume"] == 0) & (df["open"] == df["high"]) & (df["high"] == df["low"]) & (df["low"] == df["close"])
    return df[~flat], list(df.index[flat])


def load_1h(sym: str, raw_dir: str = RAW_DIR, workers: int = 4) -> tuple:
    mths = sd.months(FIRST_MONTH, LAST_MONTH)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        paths = list(ex.map(lambda ym: sd.download_month(sym, ym, raw_dir, interval="1h"), mths))
    frames = [sd.parse_zip(open(zp, "rb").read(), os.path.basename(zp), align_ms=3_600_000, on_misaligned="drop") for zp in paths]
    off = sorted(x for f in frames for x in f.attrs.get("dropped_off_grid", []))
    df = pd.concat(frames).loc[:pd.Timestamp(DATA_END)]
    df, empty = drop_empty_bars(df)
    sd.check_bars(df, sym + " 1h")
    return df, find_gaps_step(df.index, STEP["1h"]), off, empty


# ---- resampling (complete bars only) ----------------------------------------------------------------------------------------------------------------------
def resample_complete(src: pd.DataFrame, rule: str, n_src: int, origin: str = "epoch") -> tuple:
    """Aggregate src bars into rule bars.  A target bar is kept only if it contains all n_src source bars.  Returns (bars, number_dropped_incomplete)."""
    g = src.resample(rule, origin=origin, label="left", closed="left")
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last(), "volume": g["volume"].sum()})
    cnt = g["close"].count()
    keep = cnt == n_src
    dropped = int(((cnt > 0) & ~keep).sum())
    return out[keep], dropped


def to_4h(h1: pd.DataFrame) -> tuple:
    return resample_complete(h1, "4h", 4)


def to_1w(d1: pd.DataFrame) -> tuple:
    """Weeks start Monday 00:00 UTC (7-day bins anchored on a Monday, left-labelled)."""
    g = d1.resample("7D", origin=pd.Timestamp("2017-01-02"), label="left", closed="left")        # 2017-01-02 is a Monday
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last(), "volume": g["volume"].sum()})
    cnt = g["close"].count()
    keep = cnt == 7
    return out[keep], int(((cnt > 0) & ~keep).sum())


# ---- statistics -------------------------------------------------------------------------------------------------------------------------------------------
def bar_returns(bars: pd.DataFrame, step: pd.Timedelta) -> pd.Series:
    """Close-to-close simple returns between ADJACENT bars only (a return never spans a missing bar)."""
    prev_close, prev_t = bars["close"].shift(1), bars.index.to_series().shift(1)
    ok = (bars.index.to_series() - prev_t) == step
    return (bars["close"] / prev_close - 1.0)[ok]


def p_break_even(m: float, c: float) -> float:
    return 0.5 + c / (2.0 * m)


def n_needed(p_be: float) -> float:
    if p_be >= 1.0:
        return float("nan")
    return Z_SUM ** 2 * 0.25 / (p_be - 0.5) ** 2


def row_for(r: pd.Series, horizon: str, c: float, bars_per_year: dict = None) -> dict:
    a = np.abs(r.values)
    m = float(a.mean())
    pbe = p_break_even(m, c)
    impossible = pbe >= 1.0
    n = n_needed(pbe)
    years = float("nan") if impossible else n / (bars_per_year or BARS_PER_YEAR)[horizon]
    return {"n_bars": int(len(a)), "mean_abs": m, "median_abs": float(np.median(a)), "p25_abs": float(np.percentile(a, 25)), "p75_abs": float(np.percentile(a, 75)),
            "p_be": float("nan") if impossible else pbe, "p_be_text": "impossible" if impossible else f"{pbe * 100:.2f}%",
            "n_needed": n, "years_needed": years, "gap_to_ref_pp": float("nan") if impossible else (pbe - REF_ACC) * 100.0,
            "potentially_reachable": bool((not impossible) and pbe <= REACH_MAX)}


def build_tables(returns: dict) -> tuple:
    """returns[(asset, horizon)] = Series of bar returns indexed by bar start time."""
    full, by_year = [], []
    for (a, h), r in returns.items():
        for cname, c in ROUND_TRIP.items():
            full.append({"asset": a, "horizon": h, "cost": cname, "round_trip_pct": c * 100, **row_for(r, h, c)})
            for y, ry in r.groupby(r.index.year):
                by_year.append({"asset": a, "horizon": h, "year": int(y), "cost": cname, "round_trip_pct": c * 100, "thin_year": bool(len(ry) < MIN_BARS_YEAR), **row_for(ry, h, c)})
    return pd.DataFrame(full), pd.DataFrame(by_year)


# ---- outputs ----------------------------------------------------------------------------------------------------------------------------------------------
def md_table(df: pd.DataFrame) -> list:
    L = ["| Asset | Horizon | Cost (RT) | bars | mean abs r | median | p25 | p75 | break-even acc. | vs 50.9% (pp) | years of bars to detect | potentially reachable |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in df.itertuples():
        yrs = "n/a" if np.isnan(r.years_needed) else (f"{r.years_needed:.3f}" if r.years_needed < 1 else f"{r.years_needed:,.1f}")
        gap = "n/a" if np.isnan(r.gap_to_ref_pp) else f"{r.gap_to_ref_pp:+.2f}"
        L.append(f"| {r.asset} | {r.horizon} | {r.cost} {r.round_trip_pct:.2f}% | {r.n_bars} | {r.mean_abs * 100:.3f}% | {r.median_abs * 100:.3f}% | {r.p25_abs * 100:.3f}% | {r.p75_abs * 100:.3f}% | "
                 f"{r.p_be_text} | {gap} | {yrs} | {'**YES**' if r.potentially_reachable else 'no'} |")
    return L


def render_findings(full: pd.DataFrame, by_year: pd.DataFrame, data_info: dict) -> str:
    L = ["# Crypto hurdle table (descriptive only -- no gates, no models, no trading signal)", "",
         "Auto-generated by `src/crypto_hurdle.py`; no hand-entered numbers.  Nothing here is registered in `results/gate_registry.csv` or counted in the gate tally.", "",
         "Break-even accuracy p_be = 0.5 + c / (2 m), with m = mean |close-to-close return| over one bar and c = round-trip cost (CHEAP 0.40%, BASE 1.00%, STRESS 2.00%).  "
         "Reference: 50.9% = best pooled out-of-sample forex accuracy (Studies 18/29); \"potentially reachable\" = p_be <= 55%.", "", "## Data", "",
         "| Asset | 1h bars | 1h off-grid bars dropped | 1h zero-volume flat bars dropped | 1h gaps (runs / bars) | 4h bars kept (dropped incomplete) | 1d bars | 1w bars kept (dropped incomplete) |", "|---|---|---|---|---|---|---|---|"]
    for a, d in data_info.items():
        L.append(f"| {a} | {d['n1h']} | {d['n_off']} | {d['n_empty']} | {d['g1h_runs']} / {d['g1h_bars']} | {d['n4h']} ({d['drop4h']}) | {d['n1d']} | {d['n1w']} ({d['drop1w']}) |")
    reach = full[full["potentially_reachable"]]
    L += ["", "## Reading", ""]
    if len(reach) == 0:
        L.append("No full-history cell has a break-even accuracy at or below 55%.")
    else:
        L.append(f"{len(reach)} of {len(full)} full-history cells have p_be <= 55% (\"potentially reachable\"): " + "; ".join(f"{r.asset} {r.horizon} {r.cost} ({r.p_be * 100:.2f}%)" for r in reach.itertuples()) + ".")
    imp = full[full["p_be_text"] == "impossible"]
    L.append(f"{len(imp)} cells are impossible (costs exceed the average move): " + ("; ".join(f"{r.asset} {r.horizon} {r.cost}" for r in imp.itertuples()) if len(imp) else "none") + ".")
    L += ["", "## Full history", ""] + md_table(full)
    reach_y = by_year[(by_year["potentially_reachable"]) & (~by_year["thin_year"])]
    L += ["", "## Calendar-year extremes of mean |r| (full detail in `hurdle_by_year.csv`)", "", "| Asset | Horizon | lowest-volatility year (mean abs r) | highest-volatility year (mean abs r) |", "|---|---|---|---|"]
    base = by_year[(by_year["cost"] == "BASE") & (~by_year["thin_year"])]
    for (a, h), g in base.groupby(["asset", "horizon"], sort=False):
        lo, hi = g.loc[g["mean_abs"].idxmin()], g.loc[g["mean_abs"].idxmax()]
        L.append(f"| {a} | {h} | {int(lo.year)} ({lo.mean_abs * 100:.3f}%, BASE p_be {lo.p_be_text}) | {int(hi.year)} ({hi.mean_abs * 100:.3f}%, BASE p_be {hi.p_be_text}) |")
    L += ["", f"Calendar-year cells with p_be <= 55% (years with at least {MIN_BARS_YEAR} return bars): {len(reach_y)} of {int((~by_year['thin_year']).sum())}."]
    if len(reach_y):
        L += ["", "| Asset | Horizon | Year | Cost | mean abs r | p_be |", "|---|---|---|---|---|---|"] + [f"| {r.asset} | {r.horizon} | {r.year} | {r.cost} | {r.mean_abs * 100:.3f}% | {r.p_be_text} |" for r in reach_y.itertuples()]
    return "\n".join(L) + "\n"


def render_note() -> str:
    return """# Crypto hurdle table NOTE

**What this is.** A descriptive feasibility check: how accurate must a directional model be, at each holding horizon, just to break even after Malaysian-exchange costs on BTC and ETH?  It decides whether a CNN / chart-learning study on crypto is worth running.  It is NOT a strategy test, has no gates, and is not counted in the gate tally or the registry.

**Data.** Binance official public data, https://data.binance.vision spot klines (1d and 1h), BTCUSDT and ETHUSDT, monthly zips with sha256 `.CHECKSUM` verified through the Study 30 loader (`src/study30_data.py`: timestamp units ms/us per file, ordering, duplicates, OHLC sanity; gaps logged, never filled).  One deviation from the strict daily loader: some hourly bars in early 2018 (exchange maintenance, e.g. BTCUSDT 2018-02-09) carry open times off the hour grid (e.g. 09:28:14.789); they are DROPPED and logged in `off_grid_1h_<asset>.csv` (never snapped to the grid), so they behave as gaps.  Likewise zero-volume bars with open = high = low = close (exchange downtime, last price carried forward) are dropped and logged in `empty_bars_1h_<asset>.csv`.  4h bars are built from 1h (UTC-aligned) and 1w bars from 1d (Monday 00:00 UTC start); a resampled bar is kept only if every source bar exists.  Returns are computed between adjacent bars only.  No other site was used.  Raw files are git-ignored.

**Conclusion (owner decision, 2026-12-17).** Crypto chart-learning/CNN study not pursued: at BASE cost no horizon has p_be <= 55%; the only near-reachable cells (weekly, CHEAP) need 41-70 years of data to detect.

**Costs.** Round-trip = 2 x the Study 30 per-side all-in costs: CHEAP 0.40%, BASE 1.00%, STRESS 2.00%.  No separate spread, slippage, tax or funding.

**Caveats.**
- The formula p_be = 0.5 + c / (2 m) assumes accuracy is independent of move size and that up and down moves are symmetric with the same mean size.  Real models can do better or worse on big moves, and the mean |r| is dominated by fat-tailed days; the median and quartiles of |r| are shown so that skew is visible.
- Prices are USDT.  Malaysian exchanges quote MYR; the MYR/USD exposure is a stated, untested limitation (same as Study 30).
- Overlapping or autocorrelated bars are not an issue for p_be itself, but the sample-size column treats bars as independent, which is generous at short horizons where volatility clusters.
- The 50.9% reference is a forex number (best pooled out-of-sample accuracy in Studies 18/29); crypto accuracy may differ in either direction.
- Calendar years 2017 and 2026 are partial; years with fewer than 30 return bars are marked `thin_year` in `hurdle_by_year.csv` and left out of the year-extreme summary.
- This is a feasibility check, not a strategy test.  A cell flagged "potentially reachable" means only that the break-even accuracy is not obviously out of reach, not that any model reaches it.
"""


def chart(full: pd.DataFrame, out: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"CHEAP": "#2a9d8f", "BASE": "#2a6fbb", "STRESS": "#c0392b"}
    ls = {"BTCUSDT": "-", "ETHUSDT": "--"}
    mk = {"BTCUSDT": "o", "ETHUSDT": "s"}
    fig, ax = plt.subplots(figsize=(9, 5.2))
    xs = range(len(HORIZONS))
    for a in ASSETS:
        for cn in ROUND_TRIP:
            g = full[(full.asset == a) & (full.cost == cn)].set_index("horizon").reindex(HORIZONS)
            y = g["p_be"].values
            ax.plot(xs, y, ls=ls[a], marker=mk[a], color=col[cn], lw=1.6, ms=6, label=f"{a[:3]} {cn} ({ROUND_TRIP[cn] * 100:.2f}% RT)")
            for x, v in zip(xs, y):
                if np.isnan(v):
                    ax.plot(x, 1.0, marker="x", color=col[cn], ms=9)           # impossible: plotted at 100%
    ax.axhline(REF_ACC, color="k", lw=1, ls=":")
    ax.text(-0.35, REF_ACC + 0.006, "50.9% best forex OOS accuracy", ha="left", fontsize=8)
    ax.axhline(REACH_MAX, color="grey", lw=1, ls="-.")
    ax.text(-0.35, REACH_MAX + 0.006, "55% potentially-reachable line", ha="left", fontsize=8)
    ax.set_xticks(list(xs)); ax.set_xticklabels(HORIZONS)
    ax.set_ylim(0.48, 1.04); ax.set_ylabel("break-even directional accuracy"); ax.set_xlabel("holding horizon (one bar)")
    ax.set_title("Crypto break-even accuracy vs horizon (x = impossible, plotted at 100%)")
    ax.legend(ncol=2, fontsize=8, loc="upper right"); ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(os.path.join(out, "hurdle_chart.png"), dpi=130); plt.close(fig)


def run(raw_dir: str = RAW_DIR) -> None:
    returns, info = {}, {}
    for a in ASSETS:
        h1, g1, off, empty = load_1h(a, raw_dir)
        d1, g1d = sd.load_asset(a, raw_dir=raw_dir, data_end="2026-11-30", holdout=("2022-01-01", "2026-11-30"))
        h4, drop4 = to_4h(h1)
        w1, dropw = to_1w(d1)
        for h, bars in (("1h", h1), ("4h", h4), ("1d", d1), ("1w", w1)):
            returns[(a, h)] = bar_returns(bars, STEP[h])
        info[a] = {"n1h": len(h1), "g1h_runs": len(g1), "g1h_bars": int(g1["n_missing"].sum()) if len(g1) else 0, "n4h": len(h4), "drop4h": drop4, "n1d": len(d1), "n1w": len(w1), "drop1w": dropw}
        os.makedirs(os.path.join(REPO, OUT_DIR), exist_ok=True)
        g1.to_csv(os.path.join(REPO, OUT_DIR, f"gaps_1h_{a}.csv"), index=False)
        pd.DataFrame({"off_grid_open_time_utc": off}).to_csv(os.path.join(REPO, OUT_DIR, f"off_grid_1h_{a}.csv"), index=False)
        pd.DataFrame({"empty_bar_open_time_utc": empty}).to_csv(os.path.join(REPO, OUT_DIR, f"empty_bars_1h_{a}.csv"), index=False)
        info[a]["n_off"] = len(off)
        info[a]["n_empty"] = len(empty)
    full, by_year = build_tables(returns)
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    full.drop(columns=["p_be_text"]).to_csv(os.path.join(out, "hurdle_table.csv"), index=False)
    by_year.drop(columns=["p_be_text"]).to_csv(os.path.join(out, "hurdle_by_year.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_findings(full, by_year, info))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note())
    chart(full, out)
    print(open(os.path.join(out, "FINDINGS.md"), encoding="utf-8").read())


if __name__ == "__main__":
    run()
