#!/usr/bin/env python3
"""
study36_run.py -- Study 36 evaluation: events (SF Fed ME sign) -> trades on EURUSD/USDJPY D1 (Bug #30 corrected costs, swap model B) -> gates G1-G5 per horizon, verdict, MDE, report-only tables.
Pure functions are tested on synthetic data; run() reads real prices ONCE and refuses a second run.  Credit: Federal Reserve Bank of San Francisco; Acosta, Ajello, Bauer, Loria and Miranda-Agrippino (2025), SF Fed WP 2025-30.
"""
import csv
import hashlib
import json
import os
import subprocess
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study36_fomc_drift as C  # noqa: E402

RES = os.path.join(REPO, "results", "study36")
Z_ALPHA, Z_POWER = 1.6449, 0.8416
PIP = {"USDJPY": 0.01}
PAIRS = tuple(C.PAIR_SIGN)


def pip_size(pair): return PIP.get(pair, 0.0001)


def half_of(date): return 0 if date <= C.HALVES[0][1] else 1


# ----------------------------------------------------------------------------------------------------------------- trades
def build_trades(events, frames, carry_fn, cost_fn, col="ME"):
    """events: dicts with date, <col>, unscheduled.  Trades: per event, pair, horizon.  An event needs a full 5-day hold on BOTH pairs (else excluded from both horizons).  Each trade carries the opposite-direction
    net (for the shuffle null) and the always-long-USD placebo net.  Returns ({h: [trade]}, n_events_used, n_excluded)."""
    out = {h: [] for h in C.HORIZONS}
    used = excl = 0
    hmax = max(C.HORIZONS)
    for ci, ev in enumerate(events):
        v = float(ev[col])
        if v == 0:
            continue
        sign = 1 if v > 0 else -1
        if any(C.locate(frames[p][0], ev["date"], hmax) is None for p in PAIRS):
            excl += 1
            continue
        used += 1
        for p in PAIRS:
            dates, opens = frames[p]
            for h in C.HORIZONS:
                ie = C.locate(dates, ev["date"], h)[0]
                _, spread, comm = cost_fn(p, float(opens[ie]))
                cy, missing = carry_fn(p, dates[ie])
                kw = dict(spread=spread, commission=comm, carry_pa=cy, markup_pa=carry_fn.markup)
                t = C.trade(p, sign, ev["date"], h, dates, opens, **kw)
                alt = C.trade(p, -sign, ev["date"], h, dates, opens, **kw)
                pl = C.trade(p, 1, ev["date"], h, dates, opens, **kw)            # always-long-USD placebo = the hawkish trade
                t.update({"event": ci, "sign": sign, "net_alt_bp": alt["net_bp"], "placebo_bp": pl["net_bp"], "placebo_gross": pl["gross"], "carry_missing": bool(missing),
                          "half": half_of(ev["date"]), "unscheduled": ev.get("unscheduled", ""), "surprise": v})
                out[h].append(t)
    return out, used, excl


# ----------------------------------------------------------------------------------------------------------------- statistics
def _cluster_boot(n_clusters, draws=C.BOOT_DRAWS, seed=C.BOOT_SEED):
    return np.random.default_rng(seed).integers(0, n_clusters, size=(draws, n_clusters))


def _cluster_arrays(tr, key):
    """per-cluster (sum of key, count) over trades with a non-None key"""
    ids = sorted({t["event"] for t in tr})
    pos = {e: i for i, e in enumerate(ids)}
    s, n = np.zeros(len(ids)), np.zeros(len(ids))
    for t in tr:
        v = t[key] if key != "_correct" else (None if t["correct"] is None else float(t["correct"]))
        if v is None:
            continue
        s[pos[t["event"]]] += v
        n[pos[t["event"]]] += 1
    return s, n


def stats_ratio(tr, key, null, one_sided=True):
    """pooled mean of `key` over trades with event-clustered bootstrap (ratio of cluster sums).  p: recentred one-sided p for mean > null.  SE, MDE."""
    s, n = _cluster_arrays(tr, key)
    keep = n > 0
    s, n = s[keep], n[keep]
    if len(s) == 0:
        return {"n_trades": 0, "n_events": 0, "mean": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan")}
    obs = float(s.sum() / n.sum())
    idx = _cluster_boot(len(s))
    boot = s[idx].sum(axis=1) / n[idx].sum(axis=1)
    p = float(np.mean((boot - obs) >= (obs - null)))
    se = float(boot.std(ddof=1))
    return {"n_trades": int(n.sum()), "n_events": int(len(s)), "mean": obs, "p": p, "se": se, "mde": (Z_ALPHA + Z_POWER) * se}


def stats_paired(tr):
    """G2: per-event mean over its pairs of (strategy net bp - placebo net bp); paired event bootstrap, recentred one-sided p for mean > 0."""
    ids = sorted({t["event"] for t in tr})
    d = np.array([np.mean([t["net_bp"] - t["placebo_bp"] for t in tr if t["event"] == e]) for e in ids])
    obs = float(d.mean())
    boot = d[_cluster_boot(len(d))].mean(axis=1)
    return {"n_events": len(d), "diff": obs, "p": float(np.mean((boot - obs) >= obs)), "se": float(boot.std(ddof=1)), "mde": (Z_ALPHA + Z_POWER) * float(boot.std(ddof=1)),
            "strategy_mean": float(np.mean([t["net_bp"] for t in tr])), "placebo_mean": float(np.mean([t["placebo_bp"] for t in tr]))}


def holm2(p_by_h):
    order = sorted(p_by_h, key=lambda h: p_by_h[h])
    res, failed = {}, False
    for k, h in enumerate(order):
        thr = C.ALPHA / (len(order) - k)
        ok = (not failed) and p_by_h[h] < thr
        failed = failed or not ok
        res[h] = {"p": p_by_h[h], "threshold": thr, "rank": k + 1, "pass": bool(ok)}
    return res


def sign_null(tr, draws=C.NULL_SHUFFLES, seed=C.NULL_SEED):
    """Permute the surprise SIGNS across all events (counts kept; an event's two pairs move together).  Returns null mean net bp and null accuracy."""
    ids = sorted({t["event"] for t in tr})
    pos = {e: i for i, e in enumerate(ids)}
    sg = np.array([next(t["sign"] for t in tr if t["event"] == e) for e in ids])
    ev = np.array([pos[t["event"]] for t in tr])
    own, alt = np.array([t["net_bp"] for t in tr]), np.array([t["net_alt_bp"] for t in tr])
    cor = np.array([np.nan if t["correct"] is None else float(t["correct"]) for t in tr])
    rng = np.random.default_rng(seed)
    mean_net, acc = np.empty(draws), np.empty(draws)
    for s in range(draws):
        sp = rng.permutation(sg)
        same = sp[ev] == sg[ev]
        mean_net[s] = np.where(same, own, alt).mean()
        acc[s] = np.nanmean(np.where(same, cor, 1 - cor))
    return mean_net, acc


def evaluate_horizon(tr):
    n = len(tr)
    res = {"n_trades": n}
    if n < C.MIN_TRADES:
        res.update({"evaluable": False, "G1": {"p": 1.0, "pass": False}, "G2": {"p": 1.0, "pass": False}, "G3": {"pass": False}, "G4": {"pass": False}, "G5": {"pass": False}})
        return res
    res["evaluable"] = True
    ok = [t for t in tr if t["correct"] is not None]
    res["n_zero_gross"] = n - len(ok)
    g1 = stats_ratio(tr, "_correct", 0.5)
    g1["acc"] = g1.pop("mean")
    g2 = stats_paired(tr)
    g2["pass"] = bool(g2["diff"] > 0 and g2["p"] < C.ALPHA)
    g3 = stats_ratio(tr, "net_bp", 0.0)
    g3["pass"] = bool(g3["mean"] > 0)
    mn, an = sign_null(tr)
    g4 = {"mean": g3["mean"], "null_p95": float(np.percentile(mn, 95)), "null_mean": float(mn.mean()), "null_acc_p95": float(np.nanpercentile(an, 95)), "null_acc_mean": float(np.nanmean(an)), "mde": g3["mde"]}
    g4["pass"] = bool(g3["mean"] > g4["null_p95"])
    halves = []
    for k in (0, 1):
        s = [t["net_bp"] for t in tr if t["half"] == k]
        halves.append({"n_trades": len(s), "mean": float(np.mean(s)) if s else float("nan")})
    g5 = {"halves": halves, "pass": bool(all(h["n_trades"] >= C.MIN_HALF_TRADES and h["mean"] > 0 for h in halves))}
    res.update({"G1": g1, "G2": g2, "G3": g3, "G4": g4, "G5": g5})
    return res


def evaluate_set(trades_by_h):
    per = {h: evaluate_horizon(trades_by_h[h]) for h in C.HORIZONS}
    holm = holm2({h: per[h]["G1"]["p"] for h in C.HORIZONS})
    for h in C.HORIZONS:
        per[h]["G1"]["holm"] = holm[h]
        per[h]["G1"]["pass"] = bool(per[h]["evaluable"] and holm[h]["pass"])
    all5 = [h for h in C.HORIZONS if per[h]["evaluable"] and all(per[h][g]["pass"] for g in C.GATES)]
    if all5:
        verdict = "CONFIRMED"
    elif any(per[h]["G1"]["pass"] for h in C.HORIZONS):
        verdict = "NOT CONFIRMED"
    else:
        verdict = "KILLED"
    return {"per_horizon": per, "verdict": verdict, "all_five_at": all5}


# ----------------------------------------------------------------------------------------------------------------- report-only
def breakdown(tr, key):
    rows = []
    for k in sorted({t[key] for t in tr}, key=str):
        s = [t for t in tr if t[key] == k]
        ok = [t for t in s if t["correct"] is not None]
        one = len({t["pair"] for t in s}) == 1
        pz = pip_size(s[0]["pair"]) if one else float("nan")
        rows.append({key: k, "n": len(s), "acc": float(np.mean([t["correct"] for t in ok])) if ok else float("nan"), "mean_net_bp": float(np.mean([t["net_bp"] for t in s])),
                     "mean_gross_pips": float(np.mean([t["gross"] for t in s]) / pz) if one else float("nan"), "mean_net_pips": float(np.mean([t["net"] for t in s]) / pz) if one else float("nan")})
    return rows


def reaction_table(tr_by_h, fx):
    """Report-only: sign agreement of ME with the same-day USD reaction (USMPD window: USD up = EURUSD down and USDJPY up) and how often the following drift continues that reaction.
    fx = {date: (EURUSD %, USDJPY %)}.  The drift is the always-long-USD placebo gross move in bp (mean of the two pairs)."""
    out = {}
    for h, tr in tr_by_h.items():
        by = {}
        for t in tr:
            by.setdefault(t["event"], []).append(t)
        n_agree = n_ev = n_cont = n_cd = 0
        for e, ts in by.items():
            date = ts[0]["decision_date"]
            if date not in fx:
                continue
            usd_react = np.sign(-fx[date][0] + fx[date][1])
            n_ev += 1
            n_agree += int(usd_react == ts[0]["sign"])
            drift = np.mean([1e4 * t["placebo_gross"] / t["entry"] for t in ts])
            if usd_react != 0 and drift != 0:
                n_cd += 1
                n_cont += int(np.sign(drift) == usd_react)
        out[h] = {"events_with_reaction": n_ev, "me_sign_agrees_with_usd_reaction": n_agree, "events_scored_for_continuation": n_cd, "drift_continues_reaction": n_cont}
    return out


# ----------------------------------------------------------------------------------------------------------------- real run
def _sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load_inputs():
    os.environ.setdefault("AI_FOREX_DATA_DIR", "D:/ai_forex_bot/data/study17_demo")
    import bug30_recompute as b30
    import study17_candlestick as s17
    import study27_asian_sweep as s27
    import study33_data as sd
    b30.apply("fixed")
    frames = {}
    for pair in PAIRS:
        df = sd.load_d1(pair)
        frames[pair] = (df.index.to_numpy().astype("datetime64[D]"), df["Open"].to_numpy(float))
    carry_sig, markup, _ = s17.load_financing()
    cache = {}

    def carry_fn(pair, date):
        key = (pair, str(date)[:7])
        if key not in cache:
            cache[key] = s27.carry_for(pair, date, carry_sig, s17)
        v = cache[key]
        return (0.0, True) if np.isnan(v) else (float(v), False)
    carry_fn.markup = float(markup)
    ev = [r for r in csv.DictReader(open(os.path.join(RES, "events.csv"), encoding="utf-8")) if C.SCORE_FROM <= r["date"] <= C.SCORE_TO]
    return ev, frames, carry_fn, s27.cost_price


def run():
    out_json = os.path.join(RES, "gates.json")
    if os.path.exists(out_json):
        raise SystemExit("Study 36 gates.json exists: the test was already run once; refusing to run again (log any bug in the bug log and report it).")
    ev, frames, carry_fn, cost_fn = load_inputs()
    import study36_events as E
    fx = E.fx_reaction()
    sets = {"primary_ME": ("ME", ev), "stmt_report_only": ("STMT", ev), "abs_me_ge_1bp_report_only": ("ME", [r for r in ev if abs(float(r["ME"])) >= 0.01])}
    out = {"study": C.STUDY, "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip(),
           "events_sha256": _sha(os.path.join(RES, "events.csv")), "source_index_sha256": _sha(os.path.join(RES, "source_index.csv")), "sets": {}}
    all_trades = {}
    for name, (col, evs) in sets.items():
        tr, used, excl = build_trades(evs, frames, carry_fn, cost_fn, col)
        res = evaluate_set(tr)
        res.update({"events_in_set": len(evs), "events_used": used, "events_excluded_no_5d_hold": excl, "col": col,
                    "carry_missing": {h: int(sum(t["carry_missing"] for t in tr[h])) for h in C.HORIZONS}})
        res["by_pair"] = {h: breakdown(tr[h], "pair") for h in C.HORIZONS}
        res["by_half"] = {h: breakdown(tr[h], "half") for h in C.HORIZONS}
        res["by_unscheduled"] = {h: breakdown(tr[h], "unscheduled") for h in C.HORIZONS}
        res["reaction"] = reaction_table(tr, fx)
        out["sets"][name] = res
        all_trades[name] = tr
    json.dump(out, open(out_json, "w", encoding="utf-8"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(os.path.join(RES, "trades.csv"), "w", newline="", encoding="utf-8") as f:
        cols = ["set", "event", "pair", "decision_date", "horizon", "sign", "surprise", "direction", "entry_date", "exit_date", "days_held", "gross", "spread", "commission", "fin", "net", "net_bp", "placebo_bp", "correct", "half", "unscheduled", "carry_missing"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader()
        for name, tr in all_trades.items():
            for h in C.HORIZONS:
                for t in tr[h]:
                    w.writerow({"set": name, **t})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = run()
    print(json.dumps({k: v["verdict"] for k, v in r["sets"].items()}))
