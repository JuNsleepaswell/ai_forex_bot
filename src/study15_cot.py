#!/usr/bin/env python3
"""
study15_cot.py -- Study 15: retail / small-trader positioning as a CONTRARIAN FX signal.  ONE-DAY SCREEN.

Hypothesis ("who loses"), stated before any result: most retail FX traders lose money.  If their
aggregate positioning is wrong on DIRECTION (not just on costs), betting against crowded
small-trader positioning earns a return.  Pre-committed direction: CONTRARIAN.  The sign is never
flipped after the results; the opposite (trend-following) sign is report-only.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the closing rule ONLY.  No signal has
been computed.  The implementation is added in a LATER commit; git history is the evidence that
the gates preceded the results, and tests/test_study15_cot.py fails if the constants block changes
after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside
the constants block.  If S1 or S4 fails the idea is KILLED; if all four pass nothing further is built
until the owner decides on a full study.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-14; committed BEFORE any result is computed)
# =============================================================================================

# ---- data -----------------------------------------------------------------------------------
# CFTC Commitments of Traders, LEGACY, FUTURES-ONLY, official CFTC historical files (annual.txt /
# FUT86_16.txt).  Small traders = the "Nonreportable Positions (All)" long and short columns.
# Contract codes are stable per currency through the whole history (only exchange/name labels change).
COT_CONTRACT_CODES = {"EUR": "099741", "GBP": "096742", "JPY": "097741", "AUD": "232741",
                      "CAD": "090741", "CHF": "092741", "NZD": "112741"}
COT_LONG_COL = "Nonreportable Positions-Long (All)"
COT_SHORT_COL = "Nonreportable Positions-Short (All)"
SAMPLE_START_YEAR = 2004          # COT rows from 2004 on (data is complete from then; NZD has 2004-06 gaps)
# AUD's daily price series (data/lowfreq/fx_daily.csv) only starts 2006-05-16: AUD is traded from then.
# No backfill of any series.  Dukascopy SWFX sentiment: NOT obtained / not scraped (terms of use).

# ---- signal (fixed before running; NOT to be tuned) ------------------------------------------
Z_WINDOW_WEEKS = 52               # trailing weeks, STRICTLY past (the current report is not in its own window)
Z_MIN_WEEKS = 52                  # need a full window
Z_THRESHOLD = 1.0                 # trade when |z| > 1.0, else flat
SIGNAL_DIRECTION = -1             # CONTRARIAN: position = -sign(z)
HOLD_WEEKS = 1                    # re-evaluated at every release
VOL_WINDOW = 21                   # trailing realised-vol window (days), for equal-risk sizing
RISK_TOTAL = 0.10                 # annual vol budget of the fleet if every currency were active and uncorrelated
N_CURRENCIES = 7
RISK_PER_POSITION = RISK_TOTAL / N_CURRENCIES      # annual vol contributed by each active position
MAX_POSITION = 3.0                # cap on |position| per currency (fraction of NAV)
ANN_DAYS = 252

# ---- RELEASE TIMING (lookahead rule; same class as Bug #2) -----------------------------------
# COT positions are as of TUESDAY and released on FRIDAY 15:30 US Eastern (CFTC's own COT page).
# CFTC's schedule is "tentative", holidays delay a release "by one or two days".  Conservative rule:
#   release = Friday 15:30 America/New_York of the week containing the as-of date;
#   if ANY US federal holiday falls Monday-Friday of that week (or on that Friday), the release is
#   moved to 15:30 ET on the NEXT business day after that Friday (the CFTC schedule delays by 1-2 days;
#   shifting every holiday week is later-or-equal, i.e. cannot create lookahead).
# The legacy files carry NO release timestamp, so the release is derived, not observed.
RELEASE_WEEKDAY = 4               # Friday
RELEASE_HOUR_ET = 15
RELEASE_MINUTE_ET = 30
RELEASE_TZ = "America/New_York"
HOLIDAY_SHIFT = "next business day after the base Friday if any US federal holiday in Mon-Fri of that week"

# Signals for as-of dates inside these windows are EXCLUDED (publication suspended during a US
# government shutdown and later caught up in batches; CFTC's own pages give no catch-up dates, so the
# windows are conservative: they run from the shutdown start to well after the expected catch-up).
#   2013-10-01 .. 2014-01-31   shutdown 2013-10-01..10-16 (end of window is my conservative choice)
#   2018-12-22 .. 2019-03-31   shutdown 2018-12-22..2019-01-25 (end of window is my conservative choice)
#   2025-10-01 .. 2026-01-31   shutdown Oct-Nov 2025; the catch-up end date could NOT be confirmed from
#                              CFTC's pages, so (per the owner's instruction) excluded through 2026-01-31.
SHUTDOWN_EXCLUSIONS = (("2013-10-01", "2014-01-31"),
                       ("2018-12-22", "2019-03-31"),
                       ("2025-10-01", "2026-01-31"))

# ---- ENTRY PRICE ------------------------------------------------------------------------------
# Prices: data/lowfreq/fx_daily.csv = yfinance daily "Close" (X/USD), the Study 9 source (NOT FRED H.10).
# A yfinance daily FX bar is not a fixing: its time of day CANNOT be confirmed, and a bar dated D may
# close at any time up to about D 24:00 London, i.e. before or after 15:30 ET.  Rule (approved):
# the entry price must be the first price fixed STRICTLY AFTER the release timestamp; because the
# fixing time cannot be confirmed, ENTER at the NEXT TRADING DAY's Close (normally Monday): the first
# bar whose calendar date is strictly after the release date (ET).  The test compares the release
# TIMESTAMP with the EARLIEST possible fixing timestamp of the entry bar, taken as 00:00 UTC on the
# bar's date (a bar's Close cannot be fixed before the bar starts).
ENTRY_RULE = "first price bar dated strictly after the release calendar date (ET)"
BAR_EARLIEST_FIXING = "00:00 UTC on the bar date"
PRICE_FILE = os.path.join("data", "lowfreq", "fx_daily.csv")

# ---- costs and financing (same conventions as Study 14 / Study 13a) ---------------------------
COST_PER_SIDE_FX = 2e-4           # 2 bps per side on every |change in position| (Bug #10 assertion reused)
# Financing: the lagged G10 policy-rate differential is both the carry income AND the financing and is
# counted once, as in Study 14; broker mark-up = median G10 swap spread from results/broker_costs.

# ---- SCREEN GATES (generous on purpose; cheap kill test) --------------------------------------
GATE_S1_GROSS_SHARPE = 0.3        # fleet gross Sharpe, full sample
GATE_S2_NET_SHARPE = 0.2          # fleet net Sharpe after costs and financing
GATE_S3_MIN_POSITIVE_SUBPERIODS = 2   # gross Sharpe > 0 in >= 2 of N_SUBPERIODS
N_SUBPERIODS = 3                  # equal thirds by calendar month
GATE_S4_PERCENTILE = 95           # strategy gross Sharpe must beat this percentile of the null
PERM_RUNS = 500
PERM_SEED = 15
# S4 null: per currency keep the SAME number of active weeks (same trade count, 1-week holds); choose
# which weeks at random and give each a random sign; same sizing rule; fleet gross Sharpe.
GATES = ("S1", "S2", "S3", "S4")
GATES_THAT_KILL = ("S1", "S4")    # CLOSING RULE: if S1 or S4 fails the idea is KILLED
NEAR_MISS_FRAC = 0.10

# Report-only (never gates): the opposite (trend-following) sign; per-currency Sharpe; correlation of the
# signal with Study 9 carry and with the ETF trend sleeve; (Dukascopy results: not obtained).

# =============================================================================================

# IMPLEMENTATION (added after the constants were committed in f0d13f8)
import glob
import json

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

SQRT_D = np.sqrt(ANN_DAYS)
OUT_DIR = os.path.join("results", "study15")
AMENDMENTS = []          # dated, after-results decisions go here ONLY (outside the constants block)
_CAL = USFederalHolidayCalendar()
_BDAY = CustomBusinessDay(1, calendar=_CAL)


# --------------------------------------------------------------------------- statistics ----------
def sharpe_d(r) -> float:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if len(r) < 20 or r.std() < 1e-14:
        return float("nan")
    return float(r.mean() / r.std() * SQRT_D)


def month_thirds(idx: pd.DatetimeIndex, n: int = N_SUBPERIODS) -> list:
    months = pd.Series(idx.to_period("M"), index=idx)
    uniq = months.drop_duplicates().values
    out = []
    for part in np.array_split(np.arange(len(uniq)), n):
        sel = set(uniq[part])
        out.append(np.array([m in sel for m in months.values]))
    return out


def marginal_str(actual: float, gate: float) -> str:
    if not np.isfinite(actual) or gate == 0:
        return ""
    if abs(actual - gate) / abs(gate) > NEAR_MISS_FRAC:
        return ""
    return (f" (marginal pass; margin {actual - gate:+.3f})" if actual > gate
            else f" (near-miss; margin {actual - gate:+.3f})")


# --------------------------------------------------------------------------- COT data ------------
def load_cot() -> dict:
    """{ccy: DataFrame indexed by as-of date with columns long, short, net} from the official CFTC files."""
    fs = [os.path.join(REPO, "data", "cot", "x_deacot1986_2016", "FUT86_16.txt")] + \
        sorted(glob.glob(os.path.join(REPO, "data", "cot", "x_deacot20*", "annual.txt")))
    df = pd.concat([pd.read_csv(f, low_memory=False) for f in fs])
    df.columns = [c.strip() for c in df.columns]
    df["asof"] = pd.to_datetime(df["As of Date in Form YYYY-MM-DD"])
    code = df["CFTC Contract Market Code"].astype(str).str.strip().str.zfill(6)
    out = {}
    for ccy, c in COT_CONTRACT_CODES.items():
        g = df[code == c].drop_duplicates("asof").sort_values("asof").set_index("asof")
        g = g[g.index.year >= SAMPLE_START_YEAR]
        L, S = g[COT_LONG_COL].astype(float), g[COT_SHORT_COL].astype(float)
        out[ccy] = pd.DataFrame({"long": L, "short": S, "net": (L - S) / (L + S)})
    return out


def release_ts(asof) -> pd.Timestamp:
    """Derived release timestamp (tz-aware, America/New_York) of the report as of `asof` (see constants)."""
    d = pd.Timestamp(asof).normalize()
    friday = d + pd.Timedelta(days=(RELEASE_WEEKDAY - d.weekday()) % 7)
    hols = _CAL.holidays(friday - pd.Timedelta(days=4), friday)
    day = friday + _BDAY if len(hols) else friday
    return pd.Timestamp(day.year, day.month, day.day, RELEASE_HOUR_ET, RELEASE_MINUTE_ET, tz=RELEASE_TZ)


def is_excluded(asof) -> bool:
    d = pd.Timestamp(asof)
    return any(pd.Timestamp(a) <= d <= pd.Timestamp(b) for a, b in SHUTDOWN_EXCLUSIONS)


def earliest_fixing_ts(bar_date) -> pd.Timestamp:
    """Earliest possible fixing time of a daily bar dated `bar_date` (00:00 UTC on that date)."""
    return pd.Timestamp(pd.Timestamp(bar_date).date(), tz="UTC")


def entry_date(release: pd.Timestamp, price_index: pd.DatetimeIndex):
    """First price bar dated strictly after the release calendar date (ET); None if none."""
    rd = pd.Timestamp(release.tz_convert(RELEASE_TZ).date())
    pos = price_index.searchsorted(rd, side="right")
    return price_index[pos] if pos < len(price_index) else None


def zscore(net: pd.Series) -> pd.Series:
    """z of this week's net vs the PRECEDING Z_WINDOW_WEEKS observations (current value excluded)."""
    past = net.shift(1)
    mu = past.rolling(Z_WINDOW_WEEKS, min_periods=Z_MIN_WEEKS).mean()
    sd = past.rolling(Z_WINDOW_WEEKS, min_periods=Z_MIN_WEEKS).std()
    return (net - mu) / sd.where(sd > 1e-12)


# --------------------------------------------------------------------------- positions -----------
def build_entries(cot: dict, px: pd.DataFrame) -> pd.DataFrame:
    """One row per (ccy, report): asof, release, entry date, z, signal, size, valid, window end."""
    R = px.pct_change(fill_method="pad")
    vol = R.rolling(VOL_WINDOW).std() * SQRT_D
    rows = []
    for ccy, d in cot.items():
        z = zscore(d["net"])
        for asof in d.index:
            rel = release_ts(asof)
            ent = entry_date(rel, px.index)
            if ent is None:
                continue
            v = vol[ccy].loc[ent] if ccy in vol else np.nan
            ok = (np.isfinite(z.loc[asof]) and not is_excluded(asof) and np.isfinite(px[ccy].loc[ent])
                  and np.isfinite(v) and v > 0)
            size = min(RISK_PER_POSITION / v, MAX_POSITION) if ok else 0.0
            sig = float(SIGNAL_DIRECTION * np.sign(z.loc[asof])) if ok and abs(z.loc[asof]) > Z_THRESHOLD else 0.0
            rows.append(dict(ccy=ccy, asof=asof, release=rel, entry=ent, z=float(z.loc[asof]) if np.isfinite(z.loc[asof]) else np.nan,
                             valid=bool(ok), signal=sig, size=size))
    e = pd.DataFrame(rows).sort_values(["ccy", "entry"]).reset_index(drop=True)
    # holding window: position earns the returns of days (entry, next_entry]; capped at entry + 10 calendar days
    nxt = e.groupby("ccy")["entry"].shift(-1)
    cap = e["entry"] + pd.Timedelta(days=10)
    e["end"] = pd.concat([nxt, cap], axis=1).min(axis=1)
    return e


def unit_matrix(e: pd.DataFrame, ccy: str, idx: pd.DatetimeIndex):
    """Sparse (days x entries) 0/size matrix: column j is the size-scaled exposure of entry j on the days it is held."""
    from scipy import sparse
    g = e[e["ccy"] == ccy]
    rows, cols, vals = [], [], []
    for j, (ent, end, size) in enumerate(zip(g["entry"], g["end"], g["size"])):
        a, b = idx.searchsorted(ent, side="right"), idx.searchsorted(end, side="right")   # days in (entry, end]
        n = b - a
        if n > 0 and size > 0:
            rows.extend(range(a, b)); cols.extend([j] * n); vals.extend([size] * n)
    return sparse.csr_matrix((vals, (rows, cols)), shape=(len(idx), len(g))), g


def positions(e: pd.DataFrame, idx: pd.DatetimeIndex, sign: int = 1) -> pd.DataFrame:
    P = pd.DataFrame(0.0, index=idx, columns=list(COT_CONTRACT_CODES))
    for ccy in COT_CONTRACT_CODES:
        M, g = unit_matrix(e, ccy, idx)
        P[ccy] = M @ (sign * g["signal"].values)
    return P


# --------------------------------------------------------------------------- engine --------------
def fx_financing(master: pd.DatetimeIndex, ccys, carry_sig: pd.DataFrame, markup_pa: float):
    """Same construction as Study 14: lagged rate differential spread evenly over the month (income AND
    financing, counted once) and a broker mark-up per unit |position| per day."""
    me = (master + pd.offsets.MonthEnd(0)).normalize()
    n_m = pd.Series(1, index=master).groupby(me).transform("sum").values
    diff = carry_sig[ccys].reindex(me).fillna(0.0).values / 100.0 / 12.0
    F = pd.DataFrame(diff / n_m[:, None], index=master, columns=ccys)
    K = pd.DataFrame(markup_pa / 100.0 / ANN_DAYS, index=master, columns=ccys)
    return F, K


def run_fleet(P: pd.DataFrame, R: pd.DataFrame, F: pd.DataFrame, K: pd.DataFrame) -> dict:
    R = R.fillna(0.0)
    gross = (P * R).sum(axis=1)                          # price P&L only
    fin = (P * F).sum(axis=1)                            # signed financing / carry credit
    markup = (P.abs() * K).sum(axis=1)
    dP = P.diff().abs()
    dP.iloc[0] = P.iloc[0].abs()
    traded = dP.sum(axis=1)
    cost = COST_PER_SIDE_FX * traded
    tot = float(traded.sum())
    if tot > 1e-12:                                       # Bug #10 pattern assertion
        assert abs(float(cost.sum()) / tot - COST_PER_SIDE_FX) < 1e-12, "cost assertion failed"
    return {"gross": gross, "financing": fin, "markup": markup, "cost": cost,
            "net": gross + fin - markup - cost, "gross_exposure": P.abs().sum(axis=1)}


def null_sharpes(e: pd.DataFrame, idx: pd.DatetimeIndex, R: pd.DataFrame, mask: np.ndarray) -> np.ndarray:
    """Random-entry permutation null: per currency the same number of active one-week holds, placed at
    random among that currency's valid entries with random sign; same sizing; fleet GROSS Sharpe."""
    rng = np.random.default_rng(PERM_SEED)
    Rv = R.fillna(0.0)
    mats = {}
    for ccy in COT_CONTRACT_CODES:
        M, g = unit_matrix(e, ccy, idx)
        valid = np.flatnonzero(g["valid"].values)
        n_act = int((g["signal"].values != 0).sum())
        mats[ccy] = (M, valid, n_act, Rv[ccy].values)
    out = np.empty(PERM_RUNS)
    for k in range(PERM_RUNS):
        daily = np.zeros(len(idx))
        for ccy, (M, valid, n_act, r) in mats.items():
            if n_act == 0 or len(valid) == 0:
                continue
            pick = rng.choice(valid, size=min(n_act, len(valid)), replace=False)
            sgn = np.zeros(M.shape[1])
            sgn[pick] = rng.choice([-1.0, 1.0], size=len(pick))
            daily += (M @ sgn) * r
        out[k] = sharpe_d(daily[mask])
    return out


# --------------------------------------------------------------------------- evaluation ----------
def evaluate(res: dict, mask: np.ndarray, null: np.ndarray, idx: pd.DatetimeIndex) -> dict:
    g, n = res["gross"].values[mask], res["net"].values[mask]
    thirds = month_thirds(idx[mask])
    sub_gross = [sharpe_d(g[t]) for t in thirds]
    sub_net = [sharpe_d(n[t]) for t in thirds]
    sg, sn = sharpe_d(g), sharpe_d(n)
    p95 = float(np.percentile(null[np.isfinite(null)], GATE_S4_PERCENTILE))
    gates = {
        "S1": {"value": sg, "pass": bool(sg > GATE_S1_GROSS_SHARPE), "rule": f"gross Sharpe > {GATE_S1_GROSS_SHARPE}"},
        "S2": {"value": sn, "pass": bool(sn > GATE_S2_NET_SHARPE), "rule": f"net Sharpe > {GATE_S2_NET_SHARPE}"},
        "S3": {"value": int(sum(x > 0 for x in sub_gross)), "pass": bool(sum(x > 0 for x in sub_gross) >= GATE_S3_MIN_POSITIVE_SUBPERIODS),
               "rule": f"gross Sharpe > 0 in >= {GATE_S3_MIN_POSITIVE_SUBPERIODS}/{N_SUBPERIODS} sub-periods"},
        "S4": {"value": sg, "pass": bool(sg > p95), "rule": f"gross Sharpe > {GATE_S4_PERCENTILE}th pct of null ({PERM_RUNS} runs)",
               "null_p95": p95, "null_median": float(np.nanmedian(null)), "pctile_of_strategy": float((null < sg).mean() * 100)},
    }
    killed = any(not gates[k]["pass"] for k in GATES_THAT_KILL)
    return {"gates": gates, "sub_gross": sub_gross, "sub_net": sub_net, "killed": killed,
            "all_pass": all(v["pass"] for v in gates.values()),
            "gross_sharpe": sg, "net_sharpe": sn}


def verdict_text(ev: dict) -> str:
    if ev["killed"]:
        why = ", ".join(f"{k} ({ev['gates'][k]['rule']}: {ev['gates'][k]['value']:.3f})" for k in GATES_THAT_KILL if not ev["gates"][k]["pass"])
        return f"KILLED -- closing-rule gate(s) failed: {why}. Nothing further will be built."
    if ev["all_pass"]:
        return "ALL FOUR SCREEN GATES PASS. Nothing further is built; the owner decides on a full study."
    return "S1 and S4 pass but S2 and/or S3 fail: not killed by the closing rule, but not a pass; owner to decide."


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 15 (COT small-trader contrarian screen): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    g = r["eval"]["gates"]
    gs = ", ".join(f"{k} {'PASS' if g[k]['pass'] else 'FAIL'}" for k in GATES)
    return (f"Study 15 (retail-positioning contrarian one-day screen, `{OUT_DIR.replace(os.sep, '/')}/FINDINGS.md`): "
            f"gross Sharpe {r['eval']['gross_sharpe']:+.3f}, net {r['eval']['net_sharpe']:+.3f}; {gs} -- "
            f"{'idea KILLED' if r['eval']['killed'] else 'not killed'}")


# --------------------------------------------------------------------------- report-only ---------
def sleeve_correlations(net: pd.Series, mask: np.ndarray, idx: pd.DatetimeIndex) -> dict:
    """Correlation of this signal's net returns with the Study 14 carry and ETF-trend sleeves
    (control-arm sizing; weekly and daily).  Report-only."""
    import study14_combined as s14
    s9, _ = s14._lazy_imports()
    fx_m = s9._load_fx_monthly(s9.DATA_DIR)
    rates = s9._load_rates(s9.DATA_DIR)
    common = fx_m.index.intersection(rates.index)
    rates_al = rates.loc[common]
    carry_sig = s9._carry_signal(rates_al)
    ccys = [c for c in np.log(fx_m).diff().columns if c in carry_sig.columns]
    base_w = s9._form_weights(carry_sig[ccys])
    fx_px, etf_px = s14.load_fx_daily(), s14.load_etf_daily()
    master = fx_px.index.union(etf_px.index).sort_values()
    master = master[master >= pd.Timestamp("2001-01-01")]
    mk, _ = s14.parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
    sl = s14.build_sleeves(master, fx_px, etf_px, rates_al, carry_sig, base_w, mk)
    out = {}
    mine = net.reindex(master).fillna(0.0)
    msk = pd.Series(False, index=master)
    msk.loc[idx[mask]] = True
    for name in ("carry", "etf_trend"):
        u = sl[name].unit_return()
        sc = s14.monthly_scale(s14.control_sigma(u), master)
        other = s14.run_sleeve(sl[name], sc, 1.0)["net"]
        ok = msk & sc.notna()
        d = pd.concat([mine[ok], other[ok]], axis=1).dropna()
        w = d.resample("W-FRI").sum()
        out[name] = {"daily": float(d.corr().iloc[0, 1]), "weekly": float(w.corr().iloc[0, 1]), "n_days": int(len(d))}
    return out


# --------------------------------------------------------------------------- main -----------------
def main() -> None:
    os.chdir(REPO)
    sys.path.insert(0, SRC)
    import study14_combined as s14
    s9, _ = s14._lazy_imports()
    px_all = s14.load_fx_daily()[list(COT_CONTRACT_CODES)]
    px = px_all[px_all.index >= pd.Timestamp(f"{SAMPLE_START_YEAR}-01-01")]
    idx = px.index
    cot = load_cot()
    e = build_entries(cot, px)
    R = px.pct_change(fill_method="pad")

    fx_m = s9._load_fx_monthly(s9.DATA_DIR)
    rates = s9._load_rates(s9.DATA_DIR)
    common = fx_m.index.intersection(rates.index)
    carry_sig = s9._carry_signal(rates.loc[common])
    mk, mk_n = s14.parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
    F, K = fx_financing(idx, list(COT_CONTRACT_CODES), carry_sig, mk)

    # Evaluation sample: first day on which any currency has a valid signal-week position window .. last price day
    first_valid = e.loc[e["valid"], "entry"].min()
    end = min(px.index[-1], carry_sig.index[-1])
    mask = (idx > first_valid) & (idx <= end)

    P = positions(e, idx, +1)
    res = run_fleet(P, R, F, K)
    res_opp = run_fleet(positions(e, idx, -1), R, F, K)
    null = null_sharpes(e, idx, R, mask)
    ev = evaluate(res, mask, null, idx)

    per_ccy = {}
    for ccy in COT_CONTRACT_CODES:
        Pc = P.copy()
        Pc.loc[:, [c for c in Pc.columns if c != ccy]] = 0.0
        r1 = run_fleet(Pc, R, F, K)
        per_ccy[ccy] = {"gross": sharpe_d(r1["gross"].values[mask]), "net": sharpe_d(r1["net"].values[mask]),
                        "n_active_weeks": int(((e["ccy"] == ccy) & (e["signal"] != 0)).sum())}
    corr = sleeve_correlations(res["net"], mask, idx)
    out = {
        "meta": {"sample_start": str(idx[mask][0].date()), "sample_end": str(idx[mask][-1].date()), "n_days": int(mask.sum()),
                 "n_reports": int(len(e)), "n_valid": int(e["valid"].sum()), "n_active": int((e["signal"] != 0).sum()),
                 "n_excluded_shutdown": int(sum(is_excluded(a) for a in e["asof"])),
                 "fx_markup_pa": mk, "fx_markup_n": mk_n,
                 "mean_gross_exposure": float(res["gross_exposure"][mask].mean())},
        "eval": ev, "opposite_sign": {"gross": sharpe_d(res_opp["gross"].values[mask]), "net": sharpe_d(res_opp["net"].values[mask])},
        "per_currency": per_ccy, "correlations": corr,
        "pnl": {k: float(res[k][mask].sum()) for k in ("gross", "financing", "markup", "cost", "net")},
        "null": {"p5": float(np.nanpercentile(null, 5)), "p50": float(np.nanmedian(null)), "p95": ev["gates"]["S4"]["null_p95"],
                 "p99": float(np.nanpercentile(null, 99))},
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(out, open(os.path.join(OUT_DIR, "results.json"), "w", encoding="utf-8"), indent=1, default=float)
    e.drop(columns=["release"]).assign(release=e["release"].astype(str)).to_csv(os.path.join(OUT_DIR, "weekly_signals.csv"), index=False)
    pd.DataFrame({"gross": res["gross"], "net": res["net"], "in_sample": mask}).to_csv(os.path.join(OUT_DIR, "daily_returns.csv"))
    open(os.path.join(OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(out))
    print(verdict_text(ev))
    print(json.dumps({k: out["eval"]["gates"][k] for k in GATES}, indent=1, default=float))


def render(r: dict) -> str:
    ev, g, m = r["eval"], r["eval"]["gates"], r["meta"]
    L = ["# Study 15 -- retail/small-trader positioning as a contrarian FX signal (ONE-DAY SCREEN)", "",
         "Auto-generated by `src/study15_cot.py`; no hand-entered numbers. Gates were committed in `f0d13f8` before any result existed.", "",
         f"Sample (days with positions possible): {m['sample_start']} .. {m['sample_end']} ({m['n_days']} days). "
         f"COT reports used: {m['n_valid']} valid of {m['n_reports']} ({m['n_active']} active one-week holds; "
         f"{m['n_excluded_shutdown']} reports excluded by the shutdown windows). Mean gross exposure {m['mean_gross_exposure']:.2f}x NAV.", "",
         "## Verdict", "", verdict_text(ev), "",
         "| Gate | Rule | Result |", "|---|---|---|"]
    for k in GATES:
        v = g[k]
        val = f"{v['value']}/{N_SUBPERIODS}" if k == "S3" else f"{v['value']:+.3f}"
        thr = {"S1": GATE_S1_GROSS_SHARPE, "S2": GATE_S2_NET_SHARPE}.get(k)
        extra = marginal_str(v["value"], thr) if thr is not None else ""
        if k == "S4":
            extra = f"; null p95 {v['null_p95']:+.3f}, null median {v['null_median']:+.3f}, strategy at {v['pctile_of_strategy']:.1f}th pct"
        L.append(f"| {k} | {v['rule']} | **{'PASS' if v['pass'] else 'FAIL'}** ({val}{extra}) |")
    L += ["", "Gross = price P&L only. Net = gross + financing/carry credit - broker mark-up - trading cost "
          f"({COST_PER_SIDE_FX*1e4:.0f} bps per side on every position change).", "",
          f"P&L decomposition (sum of daily fractions): gross {r['pnl']['gross']:+.3f}, financing credit {r['pnl']['financing']:+.3f}, "
          f"mark-up {-r['pnl']['markup']:+.3f}, trading cost {-r['pnl']['cost']:+.3f}, net {r['pnl']['net']:+.3f}.", "",
          "## Sub-periods (equal thirds by calendar month)", "", "| Sub-period | Gross Sharpe | Net Sharpe |", "|---|---|---|"]
    for i, (a, b) in enumerate(zip(ev["sub_gross"], ev["sub_net"]), 1):
        L.append(f"| {i} | {a:+.3f} | {b:+.3f} |")
    L += ["", "## Report only (no gate)", "",
          f"- Opposite (trend-following) sign: gross Sharpe {r['opposite_sign']['gross']:+.3f}, net {r['opposite_sign']['net']:+.3f}. The contrarian sign was pre-committed and is not flipped.",
          f"- Random-entry null gross Sharpe: p5 {r['null']['p5']:+.3f}, median {r['null']['p50']:+.3f}, p95 {r['null']['p95']:+.3f}, p99 {r['null']['p99']:+.3f}.",
          "- Per currency (this signal only, fleet sizing):", "", "| Ccy | Gross Sharpe | Net Sharpe | Active weeks |", "|---|---|---|---|"]
    for c, v in r["per_currency"].items():
        L.append(f"| {c} | {v['gross']:+.3f} | {v['net']:+.3f} | {v['n_active_weeks']} |")
    c = r["correlations"]
    L += ["", f"- Correlation of net returns with Study 9 carry sleeve: weekly {c['carry']['weekly']:+.2f}, daily {c['carry']['daily']:+.2f}; "
          f"with ETF-trend sleeve: weekly {c['etf_trend']['weekly']:+.2f}, daily {c['etf_trend']['daily']:+.2f} (Study 14 control-arm sleeves).",
          "- Dukascopy SWFX sentiment: not obtained and not scraped (terms of use); no results.", "",
          "## Amendments (dated, after results)", ""]
    L += [f"- {d}: {t}" for d, t in AMENDMENTS] or ["- none"]
    L += ["", "## Limits and assumptions", "",
          "- Release timestamps are DERIVED (Friday 15:30 ET, holiday weeks shifted to the next business day), not observed; shutdown windows were chosen conservatively because CFTC's pages give no catch-up dates.",
          "- Entry is the next trading day's yfinance Close (fixing time unconfirmable); the test compares timestamps, not just dates.",
          f"- FX financing = lagged policy-rate differential (income and financing counted once) plus a {m['fx_markup_pa']:.2f}% p.a. mark-up (median of {m['fx_markup_n']} G10 pairs, one broker's Aug-2026 snapshot).",
          "- z-score uses the previous 52 observations; NZD has reporting gaps in 2004-06 so its window can span more than 52 weeks then.",
          "- Equal-risk sizing: each active position = 10%/7 annual vol / trailing 21-day vol, capped at 3x.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
