#!/usr/bin/env python3
"""
stock_hurdle.py -- descriptive hurdle table for US ETFs and US large caps (no gates, no models, no trading signal; NOT counted in the gate tally).

Question: for a Malaysian retail trader, what directional accuracy is needed just to break even after real costs, at each holding horizon (1d, 1w, 1m)?
Data: Tiingo end-of-day API (free account, own key from the environment variable TIINGO_API_KEY, never printed/logged/committed).  Tiingo terms: personal use, no
redistribution, so the raw downloaded prices live under data/stocks/raw/ (git-ignored; a test fails if any is tracked) and ONLY derived statistics are committed.
Returns use adjClose (Tiingo: close adjusted for splits and cash dividends), i.e. total-return style close-to-close returns.
1w = last trading day's adjClose of each calendar week (Mon-Sun); 1m = last trading day's adjClose of each calendar month; the unfinished final week/month is dropped.
Bursa: no free source with terms that allow download -> reported as "no data"; NO Bursa line is estimated from assumptions.

Costs: all-in % of trade value, derived below.  p_be = 0.5 + c / (2 m), "impossible" if >= 1; n_needed = 2.8^2 * 0.25 / (p_be - 0.5)^2, converted to calendar years of bars.
Reference (report-only): 50.9% best pooled out-of-sample forex accuracy (Studies 18/29); cells with p_be <= 55% are flagged "potentially reachable".
"""
import json
import os
import sys
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import crypto_hurdle as ch  # noqa: E402
import study30_data as sd  # noqa: E402

ETFS = ("SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "GLD")
LARGE_CAPS = ("AAPL", "MSFT", "AMZN", "JPM", "XOM", "JNJ", "KO")           # a survivor list: companies that are large TODAY (survivorship bias, overstates typical stocks)
TICKERS = ETFS + LARGE_CAPS
GROUP = {**{t: "US ETF" for t in ETFS}, **{t: "US large cap (survivor list)" for t in LARGE_CAPS}}
HORIZONS = ("1d", "1w", "1m")
BARS_PER_YEAR = {"1d": 252.0, "1w": 52.0, "1m": 12.0}                      # trading days / weeks / months per calendar year
BURSA_ROWS = (("Bursa", "FBM KLCI tracker ETF"), ("Bursa", "5 large KLCI constituents (survivor list)"))
BURSA_STATUS = "no data (no free source with terms allowing download)"
RAW_DIR = os.environ.get("AI_FOREX_STOCK_RAW", os.path.join(REPO, "data", "stocks", "raw"))
OUT_DIR = "results/stock_hurdle"
START_DATE = "1990-01-01"
REF_ACC, REACH_MAX, MIN_BARS_YEAR = ch.REF_ACC, ch.REACH_MAX, 4          # a calendar year needs at least 4 return bars (1m has only 12 a year)
ADJ = "adjClose (Tiingo: close adjusted for splits and cash dividends; returns are total-return style); adjOpen/adjHigh/adjLow used only for the OHLC sanity check"

# ---- cost derivation (all-in % of trade value; inputs are the owner's broker price-list values, Dec 2026, not verified fills) ---------------------------------
TRADE_USD = 2000.0
US_COMMISSION = 2 * 0.0003                                   # 2 x 0.03%
US_PLATFORM = 2 * 0.99 / TRADE_USD                           # 2 x US$0.99 on a US$2,000 trade
US_STAMP = 2 * 0.0010                                        # Malaysian stamp duty 2 x 0.10%
SST_RATE = 0.08                                              # 8% SST on commission and platform fee (stamp duty and FX spread carry none) -- INCLUDED
US_SST = SST_RATE * (US_COMMISSION + US_PLATFORM)
US_FX = 2 * 0.0025                                           # FX conversion spread 2 x 0.25%
US_BASE = US_COMMISSION + US_PLATFORM + US_STAMP + US_SST + US_FX
COSTS = {"CHEAP": US_BASE / 2, "BASE": US_BASE, "STRESS": 2 * US_BASE}   # CHEAP = half base (reference only); STRESS = 2x
BURSA_BASE = 2 * 0.0008 + 2 * 0.0003 + 2 * 0.0010            # 0.42% (brokerage + clearing + stamp); SST 8% on brokerage would add 2 x 0.08% x 8% = 0.0128% (not included in the 0.42%); NOT USED: no Bursa data


# ---- download (key only from the environment) --------------------------------------------------------------------------------------------------------------
def get_key() -> str:
    k = os.environ.get("TIINGO_API_KEY", "").strip()
    if not k:
        raise SystemExit("TIINGO_API_KEY is not set in the environment. Set it (a free Tiingo account key) and rerun; the key is never printed, logged or committed.")
    return k


def raw_path(ticker: str, raw_dir: str = RAW_DIR) -> str:
    return os.path.join(raw_dir, f"{ticker}.json")


def fetch(ticker: str, raw_dir: str = RAW_DIR, end: str = None) -> str:
    """Download one ticker's daily prices to raw_dir (skipped when the file exists).  The key goes in an Authorization header, never in the URL or in any message."""
    import requests
    path = raw_path(ticker, raw_dir)
    if os.path.exists(path):
        return path
    key = get_key()
    os.makedirs(raw_dir, exist_ok=True)
    url = f"https://api.tiingo.com/tiingo/daily/{ticker}/prices"
    r = requests.get(url, headers={"Authorization": f"Token {key}", "Content-Type": "application/json"},
                     params={"startDate": START_DATE, "endDate": end or date.today().isoformat(), "format": "json", "resampleFreq": "daily"}, timeout=60)
    if r.status_code != 200:
        raise SystemExit(f"Tiingo request for {ticker} failed: HTTP {r.status_code} (response body not shown)")
    rows = r.json()
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"Tiingo returned no price rows for {ticker}")
    open(path, "w", encoding="utf-8").write(json.dumps(rows))
    log = os.path.join(raw_dir, "_download_log.json")
    d = json.load(open(log)) if os.path.exists(log) else {}
    d[ticker] = datetime.now(timezone.utc).date().isoformat()
    json.dump(d, open(log, "w"))
    return path


# ---- parsing and checks -------------------------------------------------------------------------------------------------------------------------------------
def parse_prices(rows: list, name: str = "") -> pd.DataFrame:
    df = pd.DataFrame(rows)
    need = ["date", "adjOpen", "adjHigh", "adjLow", "adjClose", "adjVolume"]
    miss = [c for c in need if c not in df.columns]
    if miss:
        raise sd.DataError(f"{name}: missing columns {miss}")
    idx = pd.to_datetime(df["date"], utc=True).dt.tz_localize(None).dt.normalize()
    out = df[["adjOpen", "adjHigh", "adjLow", "adjClose", "adjVolume"]].astype(float)
    out.columns = ["open", "high", "low", "close", "volume"]
    out.index = pd.DatetimeIndex(idx, name="date")
    return out


def check_prices(df: pd.DataFrame, name: str = "") -> None:
    """Ordering, duplicates, NaN, OHLC sanity (adjusted OHLC; a small relative tolerance for adjustment rounding)."""
    if df.index.has_duplicates:
        raise sd.DataError(f"{name}: duplicate dates")
    if not df.index.is_monotonic_increasing:
        raise sd.DataError(f"{name}: dates not increasing")
    if df.isna().any().any():
        raise sd.DataError(f"{name}: NaN in prices")
    tol = 1e-6
    bad = ((df["low"] > df["open"] * (1 + tol)) | (df["low"] > df["close"] * (1 + tol)) | (df["high"] < df["open"] * (1 - tol)) | (df["high"] < df["close"] * (1 - tol))
           | (df[["open", "high", "low", "close"]] <= 0).any(axis=1) | (df["volume"] < 0))
    if bad.any():
        raise sd.DataError(f"{name}: {int(bad.sum())} bars fail the OHLC sanity check, first {df.index[bad][0].date()}")


def weekday_gaps(df: pd.DataFrame, min_run: int = 4) -> pd.DataFrame:
    """Runs of >= min_run missing WEEKDAYS (an ordinary exchange holiday is 1-2 weekdays and is not a gap).  Logged, never filled."""
    full = pd.bdate_range(df.index.min(), df.index.max())
    pos = full.get_indexer(full.difference(df.index))
    runs = []
    if len(pos):
        starts = np.r_[0, np.where(np.diff(pos) != 1)[0] + 1]
        ends = np.r_[starts[1:] - 1, len(pos) - 1]
        for s, e in zip(starts, ends):
            n = int(e - s + 1)
            if n >= min_run:
                runs.append((full[pos[s]], full[pos[e]], n))
    return pd.DataFrame(runs, columns=["start", "end", "n_missing_weekdays"])


def symbol_specific_gaps(df: pd.DataFrame, ref_index: pd.DatetimeIndex) -> int:
    """Trading days present in the reference (SPY) calendar but missing in this ticker after its first date: a data gap, not a holiday."""
    ref = ref_index[(ref_index >= df.index.min()) & (ref_index <= df.index.max())]
    return int(len(ref.difference(df.index)))


# ---- horizon returns ----------------------------------------------------------------------------------------------------------------------------------------
def period_closes(df: pd.DataFrame, horizon: str) -> pd.Series:
    """adjClose at the last trading day of each calendar period, indexed by the period; the unfinished final period is dropped."""
    if horizon == "1d":
        return df["close"]
    per = df.index.to_period("W-SUN" if horizon == "1w" else "M")
    c = df["close"].groupby(per).last()
    last = df.index[-1]
    nxt = last + pd.offsets.BDay(1)
    last_per = per[-1]
    complete = nxt.to_period("W-SUN" if horizon == "1w" else "M") != last_per
    return c if complete else c.iloc[:-1]


def horizon_returns(df: pd.DataFrame, horizon: str) -> tuple:
    """(returns indexed by the date/period END, number of returns dropped because they span a missing bar/period).
    1d: consecutive trading-day closes at most 4 calendar days apart (a long weekend); 1w/1m: consecutive calendar periods."""
    c = period_closes(df, horizon)
    r = c / c.shift(1) - 1.0
    if horizon == "1d":
        ok = (c.index.to_series().diff().dt.days <= 4)
    else:
        ok = pd.Series([False] + [(c.index[i] - c.index[i - 1]).n == 1 for i in range(1, len(c))], index=c.index)
    dropped = int((~ok).sum()) - 1                                           # the first bar never has a return
    r = r[ok]
    if horizon != "1d":
        r.index = r.index.to_timestamp(how="end").normalize()
    return r, max(dropped, 0)


# ---- tables -------------------------------------------------------------------------------------------------------------------------------------------------
def build_tables(returns: dict) -> tuple:
    full, by_year = [], []
    for (t, h), r in returns.items():
        for cname, c in COSTS.items():
            base = {"group": GROUP[t], "instrument": t, "horizon": h, "cost": cname, "round_trip_pct": c * 100, "status": "ok"}
            full.append({**base, **ch.row_for(r, h, c, BARS_PER_YEAR)})
            for y, ry in r.groupby(r.index.year):
                by_year.append({**base, "year": int(y), "thin_year": bool(len(ry) < MIN_BARS_YEAR), **ch.row_for(ry, h, c, BARS_PER_YEAR)})
    return pd.DataFrame(full), pd.DataFrame(by_year)


def bursa_frame() -> pd.DataFrame:
    return pd.DataFrame([{"group": g, "instrument": i, "horizon": "all", "cost": "all", "status": BURSA_STATUS} for g, i in BURSA_ROWS])


def md_table(df: pd.DataFrame) -> list:
    L = ["| Group | Instrument | Horizon | Cost (RT) | bars | mean abs r | median | p25 | p75 | break-even acc. | vs 50.9% (pp) | years of bars to detect | potentially reachable |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in df.itertuples():
        yrs = "n/a" if np.isnan(r.years_needed) else (f"{r.years_needed:.3f}" if r.years_needed < 1 else f"{r.years_needed:,.1f}")
        gap = "n/a" if np.isnan(r.gap_to_ref_pp) else f"{r.gap_to_ref_pp:+.2f}"
        L.append(f"| {r.group} | {r.instrument} | {r.horizon} | {r.cost} {r.round_trip_pct:.3f}% | {r.n_bars} | {r.mean_abs * 100:.3f}% | {r.median_abs * 100:.3f}% | {r.p25_abs * 100:.3f}% | {r.p75_abs * 100:.3f}% | "
                 f"{r.p_be_text} | {gap} | {yrs} | {'**YES**' if r.potentially_reachable else 'no'} |")
    return L


def render_findings(full: pd.DataFrame, by_year: pd.DataFrame, info: pd.DataFrame) -> str:
    L = ["# Stock hurdle table (descriptive only -- no gates, no models, no trading signal)", "",
         "Auto-generated by `src/stock_hurdle.py`; no hand-entered numbers.  Nothing here is registered in `results/gate_registry.csv` or counted in the gate tally.", "",
         "Break-even accuracy p_be = 0.5 + c / (2 m), m = mean |close-to-close return| over one bar, c = all-in round-trip cost.  "
         f"US all-in cost (from the owner's broker price list, Dec 2026): BASE {COSTS['BASE'] * 100:.3f}% of trade value (CHEAP {COSTS['CHEAP'] * 100:.3f}% = half, reference only; STRESS {COSTS['STRESS'] * 100:.3f}% = 2x).  "
         "Reference: 50.9% = best pooled out-of-sample forex accuracy (Studies 18/29); \"potentially reachable\" = p_be <= 55%.", "",
         "## Bursa", "", "| Group | Instrument | Status |", "|---|---|---|"] + [f"| {g} | {i} | {BURSA_STATUS} |" for g, i in BURSA_ROWS] + [
         "", "## Data (Tiingo, adjusted)", "", "| Ticker | Group | first bar | last bar | bars | download date | weekday gap runs >= 4 | days missing vs SPY calendar | returns dropped (1d) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in info.itertuples():
        L.append(f"| {r.ticker} | {r.group} | {r.first} | {r.last} | {r.bars} | {r.download_date} | {r.gap_runs} | {r.missing_vs_spy} | {r.dropped_1d} |")
    reach = full[full["potentially_reachable"]]
    imp = full[full["p_be_text"] == "impossible"]
    L += ["", "## Reading", "",
          f"{len(reach)} of {len(full)} full-history US cells have p_be <= 55% (\"potentially reachable\"; " + ", ".join(f"{int((reach.cost == c).sum())} at {c}" for c in COSTS) + "; each cell listed once; bold **YES** in the table below): " + ("; ".join(f"{r.instrument} {r.horizon} {r.cost} ({r.p_be * 100:.2f}%)" for r in reach.itertuples()) if len(reach) else "none") + ".",
          f"{len(imp)} cells are impossible (costs exceed the average move)" + (": " + "; ".join(f"{r.instrument} {r.horizon} {r.cost}" for r in imp.itertuples()) if len(imp) else ".") + "",
          "", "## Full history (US instruments)", ""] + md_table(full)
    base = by_year[(by_year["cost"] == "BASE") & (~by_year["thin_year"])]
    L += ["", "## Calendar-year extremes of mean |r| at BASE (full detail in `hurdle_by_year.csv`)", "", "| Instrument | Horizon | lowest-volatility year | highest-volatility year |", "|---|---|---|---|"]
    for (t, h), g in base.groupby(["instrument", "horizon"], sort=False):
        lo, hi = g.loc[g["mean_abs"].idxmin()], g.loc[g["mean_abs"].idxmax()]
        L.append(f"| {t} | {h} | {int(lo.year)} ({lo.mean_abs * 100:.3f}%, p_be {lo.p_be_text}) | {int(hi.year)} ({hi.mean_abs * 100:.3f}%, p_be {hi.p_be_text}) |")
    ry = by_year[(by_year["potentially_reachable"]) & (~by_year["thin_year"])]
    L += ["", f"Calendar-year cells with p_be <= 55% (years with at least {MIN_BARS_YEAR} return bars): {len(ry)} of {int((~by_year['thin_year']).sum())}."]
    if len(ry):
        L += ["", "| Instrument | Horizon | Year | Cost | mean abs r | p_be |", "|---|---|---|---|---|---|"] + [f"| {r.instrument} | {r.horizon} | {r.year} | {r.cost} | {r.mean_abs * 100:.3f}% | {r.p_be_text} |" for r in ry.itertuples()]
    return "\n".join(L) + "\n"


def render_note(info: pd.DataFrame) -> str:
    dl = ", ".join(sorted(set(info["download_date"])))
    return f"""# Stock hurdle table NOTE

**What this is.** A descriptive feasibility check: how accurate must a directional model be, at each holding horizon (1d, 1w, 1m), just to break even after the costs a Malaysian retail trader pays on US ETFs and US large caps?  It is NOT a strategy test, has no gates, and is not counted in the gate tally or the registry.

**Data source.** Tiingo end-of-day API (free account; key read only from the environment variable `TIINGO_API_KEY`, never printed, logged or committed).  Download date(s): {dl}.  Tiingo's terms allow personal/internal use and forbid redistribution, so raw prices are stored under `data/stocks/raw/` (git-ignored; `tests/test_stock_hurdle.py` fails if any raw price file is tracked) and ONLY derived statistics are committed.

**Adjustment method.** {ADJ}.  1w and 1m returns use the adjClose of the last trading day of each calendar week (Mon-Sun) / month; the unfinished final week and month are dropped; a return is computed only between consecutive periods (daily: between trading days at most 4 calendar days apart).  Exchange holidays are not gaps; runs of 4 or more missing weekdays and days missing relative to the SPY calendar are logged in FINDINGS and never filled.

**Bursa.** No free source with terms allowing download was found, so Bursa rows read "{BURSA_STATUS}".  No Bursa line is estimated from assumptions.  (Cost inputs on file for a future Bursa run: brokerage 2 x 0.08% + clearing 2 x 0.03% + stamp duty 2 x 0.10% = {BURSA_BASE * 100:.2f}%; 8% SST on brokerage, 2 x 0.08% x 8% = 0.0128%, would be extra.  Not used.)

**Costs (all-in % of trade value; the owner's broker price-list inputs, Dec 2026, not verified fills).**
US base, on a US$2,000 trade: commission 2 x 0.03% = {US_COMMISSION * 100:.3f}%; platform fee 2 x US$0.99 = {US_PLATFORM * 100:.3f}%; Malaysian stamp duty 2 x 0.10% = {US_STAMP * 100:.3f}%; 8% SST on commission and platform fee = {US_SST * 100:.4f}% (INCLUDED); FX conversion spread 2 x 0.25% = {US_FX * 100:.3f}%.  Total BASE = {US_BASE * 100:.3f}%; the FX conversion spread is {US_FX / US_BASE * 100:.0f}% of the BASE cost, so an investor who converts once and holds USD faces roughly the CHEAP column; STRESS = 2x = {COSTS['STRESS'] * 100:.3f}%; CHEAP = half = {COSTS['CHEAP'] * 100:.3f}% (reference only).

**Caveats.**
- The formula assumes accuracy is independent of move size and moves are symmetric; real models can do better or worse on big moves.
- Volatility clustering makes the sample-size column (n_needed, in calendar years of bars: 252 days, 52 weeks or 12 months a year) optimistic; bars are treated as independent.
- The large-cap list (AAPL, MSFT, AMZN, JPM, XOM, JNJ, KO) is a survivor list of companies that are large today: it overstates typical stock behaviour.  The ETF list is also chosen with hindsight.
- Costs are inputs from broker price lists (Dec 2026), not verified fills; the Malaysian stamp duty and SST treatment is the owner's stated input.  Round-trip cost is fixed per trade regardless of horizon; no financing, dividends tax or withholding tax is modelled.
- Total-return style adjusted prices include reinvested dividends, so |r| is marginally larger than price-only moves.
- The 50.9% reference is a forex number; equity accuracy may differ in either direction.
- This is a feasibility check, not a strategy test.  "Potentially reachable" means only that the break-even accuracy is not obviously out of reach.
"""


def chart(full: pd.DataFrame, out: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"CHEAP": "#2a9d8f", "BASE": "#2a6fbb", "STRESS": "#c0392b"}
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    xs = np.arange(len(HORIZONS))
    for cn in COSTS:
        meds, los, his = [], [], []
        for h in HORIZONS:
            v = full[(full.cost == cn) & (full.horizon == h)]["p_be"].values
            v = np.where(np.isnan(v), 1.0, v)                                 # impossible -> 100%
            meds.append(np.median(v)); los.append(v.min()); his.append(v.max())
        ax.fill_between(xs, los, his, color=col[cn], alpha=.15)
        ax.plot(xs, meds, color=col[cn], marker="o", lw=1.8, label=f"{cn} ({COSTS[cn] * 100:.2f}% RT): median, band = min-max")
    ax.axhline(REF_ACC, color="k", lw=1, ls=":"); ax.text(-0.15, REF_ACC + 0.004, "50.9% best forex OOS accuracy", fontsize=8)
    ax.axhline(REACH_MAX, color="grey", lw=1, ls="-."); ax.text(-0.15, REACH_MAX + 0.004, "55% potentially-reachable line", fontsize=8)
    ax.set_xticks(xs); ax.set_xticklabels(HORIZONS)
    ax.set_ylim(0.48, min(1.0, ax.get_ylim()[1])); ax.set_ylabel("break-even directional accuracy"); ax.set_xlabel("holding horizon (one bar)")
    ax.set_title("US stocks/ETFs (14 instruments, Tiingo): break-even accuracy vs horizon"); ax.legend(fontsize=8, loc="upper right"); ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(os.path.join(out, "hurdle_chart.png"), dpi=130); plt.close(fig)


def run(raw_dir: str = RAW_DIR) -> None:
    get_key() if any(not os.path.exists(raw_path(t, raw_dir)) for t in TICKERS) else None
    frames, returns, info = {}, {}, []
    log_p = os.path.join(raw_dir, "_download_log.json")
    log = json.load(open(log_p)) if os.path.exists(log_p) else {}
    for t in TICKERS:
        p = fetch(t, raw_dir)
        df = parse_prices(json.load(open(p)), t)
        check_prices(df, t)
        frames[t] = df
    ref = frames["SPY"].index
    for t in TICKERS:
        df = frames[t]
        dropped = {}
        for h in HORIZONS:
            returns[(t, h)], dropped[h] = horizon_returns(df, h)
        g = weekday_gaps(df)
        dl = log.get(t) or datetime.fromtimestamp(os.path.getmtime(raw_path(t, raw_dir)), timezone.utc).date().isoformat()
        info.append({"ticker": t, "group": GROUP[t], "first": f"{df.index.min():%Y-%m-%d}", "last": f"{df.index.max():%Y-%m-%d}", "bars": len(df), "download_date": dl,
                     "gap_runs": len(g), "missing_vs_spy": symbol_specific_gaps(df, ref), "dropped_1d": dropped["1d"], "adjustment": "adjClose"})
        os.makedirs(os.path.join(REPO, OUT_DIR), exist_ok=True)
        if len(g):
            g.to_csv(os.path.join(REPO, OUT_DIR, f"gaps_{t}.csv"), index=False)
    info = pd.DataFrame(info)
    full, by_year = build_tables(returns)
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    pd.concat([full.drop(columns=["p_be_text"]), bursa_frame()], ignore_index=True).to_csv(os.path.join(out, "hurdle_table.csv"), index=False)
    by_year.drop(columns=["p_be_text"]).to_csv(os.path.join(out, "hurdle_by_year.csv"), index=False)
    info.to_csv(os.path.join(out, "data_summary.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_findings(full, by_year, info))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note(info))
    chart(full, out)
    print(open(os.path.join(out, "FINDINGS.md"), encoding="utf-8").read())


if __name__ == "__main__":
    run()
