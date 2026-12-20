#!/usr/bin/env python3
"""
study37_run.py -- Study 37 evaluation: pooled fixed-effects slope (P) and trading gates G2-G5 (G1 report-only) on observations built by study37_month_end_fix.build_observations.
Pure functions are tested on synthetic data; run() reads real prices ONCE and refuses a second run.
"""
import json
import hashlib
import os
import subprocess
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study37_month_end_fix as C  # noqa: E402

RES = os.path.join(REPO, "results", "study37")
Z_ALPHA, Z_POWER = 1.6449, 0.8416
FX_DIR = os.environ.get("AI_FOREX_DATA_DIR", "D:/ai_forex_bot/data/study17_demo")
EQ_DIR = os.environ.get("AI_FOREX_STOCK_RAW", "D:/ai_forex_bot/data/stocks/raw")
PAPER_SLOPE_BP_PER_PP = -1.42


# ----------------------------------------------------------------------------------------------------------------- matrices
def months_of(obs): return sorted({o["month"] for o in obs})


def to_matrix(obs, key, months=None, pairs=C.PAIRS, fill=np.nan):
    months = months or months_of(obs)
    pos = {m: i for i, m in enumerate(months)}
    A = np.full((len(months), len(pairs)), fill, dtype=float)
    for o in obs:
        if o["pair"] in pairs and o["month"] in pos:
            v = o[key]
            A[pos[o["month"]], pairs.index(o["pair"])] = np.nan if v is None else float(v)
    return A


def _counts(idx, n):
    return np.stack([np.bincount(r, minlength=n) for r in idx]).astype(float)


def _boot_idx(n, draws=C.BOOT_DRAWS, seed=C.BOOT_SEED):
    return np.random.default_rng(seed).integers(0, n, size=(draws, n))


# ----------------------------------------------------------------------------------------------------------------- primary slope
def _fe_slope(W, M, X, Y):
    """Pair-fixed-effects OLS slope for month weights W (D x months): pooled within-pair slope of Y on X over the cells with M == 1."""
    MX, MY = M * X, M * Y
    n, sx, sy = W @ M, W @ MX, W @ MY
    sxx, sxy = W @ (MX * X), W @ (MX * Y)
    with np.errstate(divide="ignore", invalid="ignore"):
        ok = n > 0
        num = np.where(ok, sxy - sx * sy / np.where(ok, n, 1), 0.0).sum(axis=1)
        den = np.where(ok, sxx - sx * sx / np.where(ok, n, 1), 0.0).sum(axis=1)
        return num / den


def slope_stats(obs, pairs=C.PAIRS, draws=C.BOOT_DRAWS, seed=C.BOOT_SEED):
    """P: y = a_pair + b x, b < 0.  Month-clustered recentred bootstrap p = mean(b* - b_hat <= b_hat); CR1 cluster-robust t (report-only); SE and MDE (bp per percentage point)."""
    sub = [o for o in obs if o["pair"] in pairs]
    months = months_of(sub)
    nm = len(months)
    if nm < 3:
        return {"n_obs": len(sub), "n_months": nm, "slope": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan"), "t_cr1": float("nan")}
    X, Y = to_matrix(sub, "x", months, pairs), to_matrix(sub, "y_bp", months, pairs)
    M = (~np.isnan(X)).astype(float)
    X, Y = np.nan_to_num(X), np.nan_to_num(Y)
    b = float(_fe_slope(np.ones((1, nm)), M, X, Y)[0])
    boot = _fe_slope(_counts(_boot_idx(nm, draws, seed), nm), M, X, Y)
    p = float(np.mean((boot - b) <= b))
    se = float(np.nanstd(boot, ddof=1))
    # CR1 cluster-robust t with pair fixed effects
    n_i = M.sum(axis=0)
    xbar, ybar = (M * X).sum(axis=0) / np.maximum(n_i, 1), (M * Y).sum(axis=0) / np.maximum(n_i, 1)
    xt, yt = M * (X - xbar), M * (Y - ybar)
    den = float((xt * xt).sum())
    e = M * (yt - b * xt)
    score = (xt * e).sum(axis=1)
    N, K, G = int(M.sum()), 1 + int((n_i > 0).sum()), nm
    t_cr1 = float("nan")
    if den > 0 and N > K and G > 1:
        v = float((score ** 2).sum()) / den ** 2 * (G / (G - 1)) * ((N - 1) / (N - K))
        t_cr1 = b / np.sqrt(v) if v > 0 else float("nan")
    return {"n_obs": int(N), "n_months": nm, "slope": b, "p": p, "se": se, "mde": (Z_ALPHA + Z_POWER) * se, "t_cr1": float(t_cr1)}


# ----------------------------------------------------------------------------------------------------------------- trading statistics
def _month_sums(obs, key):
    months = months_of(obs)
    pos = {m: i for i, m in enumerate(months)}
    s, n = np.zeros(len(months)), np.zeros(len(months))
    for o in obs:
        v = (None if o["correct"] is None else float(o["correct"])) if key == "_correct" else o[key]
        if v is None:
            continue
        s[pos[o["month"]]] += v
        n[pos[o["month"]]] += 1
    keep = n > 0
    return s[keep], n[keep]


def stats_ratio(obs, key, null):
    """Pooled mean of `key` with a month-clustered bootstrap (ratio of cluster sums); recentred one-sided p for mean > null."""
    s, n = _month_sums(obs, key)
    if len(s) == 0:
        return {"n_trades": 0, "n_months": 0, "mean": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan")}
    obs_mean = float(s.sum() / n.sum())
    idx = _boot_idx(len(s))
    boot = s[idx].sum(axis=1) / n[idx].sum(axis=1)
    return {"n_trades": int(n.sum()), "n_months": int(len(s)), "mean": obs_mean, "p": float(np.mean((boot - obs_mean) >= (obs_mean - null))),
            "se": float(boot.std(ddof=1)), "mde": (Z_ALPHA + Z_POWER) * float(boot.std(ddof=1))}


def stats_paired(obs):
    """G2: per month the mean over its pairs of (strategy net bp - placebo net bp); paired month bootstrap, recentred one-sided p for mean > 0."""
    months = months_of(obs)
    d = np.array([np.mean([o["net_bp"] - o["placebo_bp"] for o in obs if o["month"] == m]) for m in months])
    diff = float(d.mean())
    boot = d[_boot_idx(len(d))].mean(axis=1)
    se = float(boot.std(ddof=1))
    return {"n_months": len(d), "diff": diff, "p": float(np.mean((boot - diff) >= diff)), "se": se, "mde": (Z_ALPHA + Z_POWER) * se,
            "strategy_mean": float(np.mean([o["net_bp"] for o in obs])), "placebo_mean": float(np.mean([o["placebo_bp"] for o in obs]))}


def permute_rows(L, rng):
    """One permutation of the month-level sign vectors: whole rows (months) are shuffled, the five signs of a month stay together."""
    return L[rng.permutation(L.shape[0])]


def sign_null(obs, draws=C.NULL_SHUFFLES, seed=C.NULL_SEED):
    months = months_of(obs)
    L = to_matrix(obs, "L", months)
    own, alt = to_matrix(obs, "net_bp", months), to_matrix(obs, "net_alt_bp", months)
    cor = to_matrix(obs, "correct", months)
    rng = np.random.default_rng(seed)
    mean_net, acc = np.empty(draws), np.empty(draws)
    for s in range(draws):
        Lp = permute_rows(L, rng)
        valid = ~np.isnan(L) & ~np.isnan(Lp)
        same = Lp == L
        mean_net[s] = np.where(same, own, alt)[valid].mean() if valid.any() else np.nan
        c = np.where(same, cor, 1.0 - cor)[valid]
        acc[s] = np.nanmean(c) if np.isfinite(c).any() else np.nan
    return mean_net, acc


def halves(obs):
    months = months_of(obs)
    k = -(-len(months) // 2)
    first = set(months[:k])
    out = []
    for grp in (first, set(months) - first):
        s = [o["net_bp"] for o in obs if o["month"] in grp]
        out.append({"n_months": len(grp), "n_trades": len(s), "mean": float(np.mean(s)) if s else float("nan")})
    return out


def verdict(res):
    """KILLED if P fails or the study is not evaluable; CONFIRMED if P and G2-G5 pass; NOT CONFIRMED otherwise."""
    if not res.get("evaluable", False) or not res["P"]["pass"]:
        return "KILLED"
    return "CONFIRMED" if all(res[g]["pass"] for g in C.GATES[1:]) else "NOT CONFIRMED"


def evaluate(obs):
    months = months_of(obs)
    res = {"n_obs": len(obs), "n_months": len(months)}
    if len(months) < C.MIN_MONTHS or len(obs) < C.MIN_OBS:
        res.update({"evaluable": False, "P": {"p": 1.0, "pass": False}, "G2": {"p": 1.0, "pass": False}, "G3": {"pass": False}, "G4": {"pass": False}, "G5": {"pass": False}})
        res["verdict"] = verdict(res)
        return res
    res["evaluable"] = True
    P = slope_stats(obs)
    P["pass"] = bool(P["slope"] < 0 and P["p"] < C.ALPHA)
    P["slope_vs_paper_bp_per_pp"] = PAPER_SLOPE_BP_PER_PP
    g1 = stats_ratio(obs, "_correct", 0.5)
    g1["acc"] = g1.pop("mean")
    g2 = stats_paired(obs)
    g2["pass"] = bool(g2["diff"] > 0 and g2["p"] < C.ALPHA)
    g3 = stats_ratio(obs, "net_bp", 0.0)
    g3["pass"] = bool(g3["mean"] > 0)
    mn, an = sign_null(obs)
    g4 = {"mean": g3["mean"], "null_p95": float(np.nanpercentile(mn, 95)), "null_mean": float(np.nanmean(mn)), "null_acc_p95": float(np.nanpercentile(an, 95)), "null_acc_mean": float(np.nanmean(an)), "mde": g3["mde"]}
    g4["pass"] = bool(g3["mean"] > g4["null_p95"])
    hv = halves(obs)
    g5 = {"halves": hv, "pass": bool(all(h["n_months"] >= C.MIN_HALF_MONTHS and h["mean"] > 0 for h in hv))}
    res.update({"P": P, "G1": g1, "G2": g2, "G3": g3, "G4": g4, "G5": g5})
    res["verdict"] = verdict(res)
    return res


def breakdown(obs, key):
    rows = []
    for k in sorted({o[key] for o in obs}, key=str):
        s = [o for o in obs if o[key] == k]
        ok = [o for o in s if o["correct"] is not None]
        row = {key: k, "n": len(s), "acc": float(np.mean([o["correct"] for o in ok])) if ok else float("nan"), "mean_net_bp": float(np.mean([o["net_bp"] for o in s]))}
        if key == "pair":
            sl = slope_stats(s, pairs=(k,))
            row.update({"slope": sl["slope"], "slope_p": sl["p"]})
        rows.append(row)
    return rows


def add_half(obs):
    months = months_of(obs)
    k = -(-len(months) // 2)
    first = set(months[:k])
    for o in obs:
        o["half"] = 0 if o["month"] in first else 1
    return obs


# ----------------------------------------------------------------------------------------------------------------- real run
def _sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load_inputs():
    import json as _json
    import pandas as pd
    os.environ.setdefault("AI_FOREX_DATA_DIR", FX_DIR)
    import bug30_recompute as b30
    import study27_asian_sweep as s27
    b30.apply("fixed")
    need = {C.US_PROXY, C.COMMON_FOREIGN_REPORT_ONLY, C.EUR_PROXY_REPORT_ONLY, *C.FOREIGN_PROXY.values()}
    eq = {}
    for t in need:
        rows = _json.load(open(os.path.join(EQ_DIR, t + ".json")))
        eq[t] = pd.Series({pd.Timestamp(r["date"][:10]): float(r["adjClose"]) for r in rows}).sort_index()
    d1, opens = {}, {}
    for pair in C.PAIRS:
        h1 = pd.read_csv(os.path.join(FX_DIR, pair + "_H1.csv"), parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time").iloc[:-1]
        opens[pair] = C.window_opens(h1["Open"])
        dd = pd.read_csv(os.path.join(FX_DIR, pair + "_D1.csv"), parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time").iloc[:-1]
        d1[pair] = dd["Close"].astype(float).set_axis(dd.index.normalize())
    return eq, d1, opens, s27.cost_price


def run():
    out_json = os.path.join(RES, "gates.json")
    if os.path.exists(out_json):
        raise SystemExit("Study 37 gates.json exists: the test was already run once; refusing to run again (log any bug in the bug log and report it).")
    eq, d1, opens, cost_fn = load_inputs()
    ev = C.event_days(eq[C.US_PROXY].index)
    assert len(ev) == C.EXPECTED_MONTHS, "event count differs from the frozen EXPECTED_MONTHS"
    sets = {"primary": dict(mode="local", proxy=None), "vgk_report_only": dict(mode="local", proxy={**C.FOREIGN_PROXY, "EURUSD": C.EUR_PROXY_REPORT_ONLY}),
            "raw_usd_etf_report_only": dict(mode="raw", proxy=None), "common_efa_report_only": dict(mode="common", proxy=None)}
    out = {"study": C.STUDY, "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip(), "events": len(ev), "sets": {}}
    all_obs = {}
    for name, kw in sets.items():
        obs, dropped = C.build_observations(ev, eq, d1, opens, cost_fn, **kw)
        add_half(obs)
        res = evaluate(obs)
        res["dropped"] = dropped
        res["by_pair"] = breakdown(obs, "pair")
        res["by_half"] = breakdown(obs, "half")
        out["sets"][name] = res
        all_obs[name] = obs
    cev = C.control_events(ev, eq[C.US_PROXY].index)
    cobs, cdrop = C.build_observations(cev, eq, d1, opens, cost_fn, mode="local")
    out["control_day_report_only"] = {**slope_stats(cobs), "n_control_days": len(cev), "dropped": cdrop}
    json.dump(out, open(out_json, "w", encoding="utf-8"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    import csv
    cols = ["set", "month", "date", "pair", "x", "L", "direction", "y_bp", "gross", "spread", "commission", "net", "net_bp", "net_alt_bp", "placebo_bp", "correct", "half"]
    with open(os.path.join(RES, "trades.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for name, obs in all_obs.items():
            for o in obs:
                w.writerow({"set": name, **o})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run()
    print(json.dumps({k: v["verdict"] for k, v in r["sets"].items()}))
