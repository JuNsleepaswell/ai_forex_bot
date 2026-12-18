#!/usr/bin/env python3
"""
study35_run.py -- Study 35 evaluation: joins the (frozen) LLM labels to D1 prices, builds the trades with study35_cb_llm.trade (corrected costs, swap model B), computes the four gates per horizon,
the verdict, the MDE and the report-only tables.  Pure functions (stats_*, evaluate_set) are tested on synthetic data; run() reads real prices ONCE and refuses to run a second time.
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
import study35_cb_llm as C  # noqa: E402

RES = os.path.join(REPO, "results", "study35")
Z_ALPHA, Z_POWER = 1.6449, 0.8416            # one-sided 5% and 80% power: MDE = (Z_ALPHA + Z_POWER) x SE
PIP = {"USDJPY": 0.01}                        # pip size (report-only); 0.0001 otherwise


def pip_size(pair): return PIP.get(pair, 0.0001)


# ----------------------------------------------------------------------------------------------------------------- statistics
def boot_idx(n, draws=C.BOOT_DRAWS, seed=C.BOOT_SEED):
    return np.random.default_rng(seed).integers(0, n, size=(draws, n))


def stats_acc(correct):
    """correct: 0/1 array (one entry per event = one cluster).  Recentred one-sided p for acc > 0.5, SE and MDE."""
    v = np.asarray(correct, float)
    n = len(v)
    if n == 0:
        return {"n": 0, "acc": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan")}
    obs = float(v.mean())
    boot = v[boot_idx(n)].mean(axis=1)
    p = float(np.mean((boot - obs) >= (obs - 0.5)))
    se = float(boot.std(ddof=1))
    return {"n": n, "acc": obs, "p": p, "se": se, "mde": (Z_ALPHA + Z_POWER) * se}


def stats_paired(diff):
    """diff: per-common-event (LLM correct - baseline correct).  Recentred one-sided p for mean > 0."""
    v = np.asarray(diff, float)
    n = len(v)
    if n == 0:
        return {"n": 0, "diff": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan")}
    obs = float(v.mean())
    boot = v[boot_idx(n)].mean(axis=1)
    p = float(np.mean((boot - obs) >= obs))
    se = float(boot.std(ddof=1))
    return {"n": n, "diff": obs, "p": p, "se": se, "mde": (Z_ALPHA + Z_POWER) * se}


def stats_mean(x):
    v = np.asarray(x, float)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "se": float("nan"), "mde": float("nan")}
    boot = v[boot_idx(n)].mean(axis=1)
    se = float(boot.std(ddof=1))
    return {"n": n, "mean": float(v.mean()), "se": se, "mde": (Z_ALPHA + Z_POWER) * se}


def holm2(p_by_h):
    """Holm across the two horizons: sorted p, smallest < ALPHA/2 then largest < ALPHA (a failed step fails all later ones)."""
    order = sorted(p_by_h, key=lambda h: p_by_h[h])
    res, failed = {}, False
    for k, h in enumerate(order):
        thr = C.ALPHA / (len(order) - k)
        ok = (not failed) and p_by_h[h] < thr
        failed = failed or not ok
        res[h] = {"p": p_by_h[h], "threshold": thr, "rank": k + 1, "pass": bool(ok)}
    return res


def label_null(banks, own_dir, correct, net_own, net_alt, draws=C.NULL_SHUFFLES, seed=C.NULL_SEED):
    """Within-bank permutations of the LLM's labels (= directions).  Per trade i: net_own[i] / net_alt[i] = net bp with its own / the opposite direction, correct[i] = 1/0/nan (nan = zero gross).
    Returns arrays of null mean net bp and null accuracy."""
    banks = np.asarray(banks)
    d = np.asarray(own_dir)
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(banks == b) for b in sorted(set(banks))]
    mean_net, acc = np.empty(draws), np.empty(draws)
    cor = np.asarray(correct, float)
    for s in range(draws):
        dp = d.copy()
        for g in groups:
            dp[g] = d[rng.permutation(g)]
        same = dp == d
        mean_net[s] = np.where(same, net_own, net_alt).mean()
        c = np.where(same, cor, 1 - cor)
        acc[s] = np.nanmean(c)
    return mean_net, acc


# ----------------------------------------------------------------------------------------------------------------- trades
def build_trades(events, base, frames, carry_fn, cost_fn, label_key="binary"):
    """events: label rows (dicts); base: {(bank,date): call}; frames: {pair: (dates, opens)}; returns {h: [trade dict]} with the opposite-direction net and the baseline trade attached."""
    out = {h: [] for h in C.HORIZONS}
    for ev in events:
        lab = ev[label_key]
        if lab not in ("hawkish", "dovish"):
            continue
        bank, date = ev["bank"], ev["date"]
        pair = C.PAIR[bank]
        dates, opens = frames[pair]
        for h in C.HORIZONS:
            loc = C.locate(dates, date, h)
            if loc is None:
                continue
            en = float(opens[loc[0]])
            _, spread, comm = cost_fn(pair, en)
            cy, missing = carry_fn(pair, dates[loc[0]])
            kw = dict(spread=spread, commission=comm, carry_pa=cy, markup_pa=carry_fn.markup)
            t = C.trade(bank, lab, date, h, dates, opens, **kw)
            alt = C.trade(bank, "dovish" if lab == "hawkish" else "hawkish", date, h, dates, opens, **kw)
            t.update({"pair": pair, "label": lab, "net_alt_bp": alt["net_bp"], "carry_missing": bool(missing), "p_hawkish": float(ev.get("binary_p_hawkish") or "nan") if label_key == "binary" else float("nan")})
            call = base.get((bank, date), "hold")
            t["base_call"] = call
            if call in ("hike", "cut"):
                bt = C.trade(bank, "hawkish" if call == "hike" else "dovish", date, h, dates, opens, **kw)
                t["base_correct"] = bt["correct"]
            else:
                t["base_correct"] = None
            out[h].append(t)
    return out


def evaluate_horizon(tr):
    """Gate statistics for one horizon's trades (list of dicts).  NOT EVALUABLE below MIN_TRADES."""
    n = len(tr)
    res = {"n_trades": n}
    if n < C.MIN_TRADES:
        res.update({"evaluable": False, "G1": {"p": 1.0, "pass": False}, "G2": {"p": 1.0, "pass": False}, "G3": {"pass": False}, "G4": {"pass": False}})
        return res
    res["evaluable"] = True
    ok = [t for t in tr if t["correct"] is not None]
    res["n_zero_gross"] = n - len(ok)
    g1 = stats_acc([1.0 if t["correct"] else 0.0 for t in ok])
    com = [t for t in ok if t["base_correct"] is not None]
    g2 = stats_paired([float(t["correct"]) - float(t["base_correct"]) for t in com]) if len(com) >= C.MIN_COMMON_EVENTS else {"n": len(com), "diff": float("nan"), "p": 1.0, "se": float("nan"), "mde": float("nan")}
    g2["evaluable"] = len(com) >= C.MIN_COMMON_EVENTS
    g2["llm_acc"] = float(np.mean([float(t["correct"]) for t in com])) if com else float("nan")
    g2["base_acc"] = float(np.mean([float(t["base_correct"]) for t in com])) if com else float("nan")
    g2["pass"] = bool(g2["evaluable"] and g2["p"] < C.ALPHA)
    nb = [t["net_bp"] for t in tr]
    g3 = stats_mean(nb)
    g3["pass"] = bool(g3["mean"] > 0)
    cor = [np.nan if t["correct"] is None else float(t["correct"]) for t in tr]
    mean_null, acc_null = label_null([t["bank"] for t in tr], [t["direction"] for t in tr], cor, nb, [t["net_alt_bp"] for t in tr])
    g4 = {"mean": g3["mean"], "null_p95": float(np.percentile(mean_null, 95)), "null_mean": float(mean_null.mean()), "null_acc_p95": float(np.nanpercentile(acc_null, 95)), "null_acc_mean": float(np.nanmean(acc_null))}
    g4["pass"] = bool(g3["mean"] > g4["null_p95"])
    g4["mde"] = g3["mde"]
    res.update({"G1": g1, "G2": g2, "G3": g3, "G4": g4})
    return res


def evaluate_set(trades_by_h):
    """Per-horizon results, Holm over G1, verdict."""
    per = {h: evaluate_horizon(trades_by_h[h]) for h in C.HORIZONS}
    holm = holm2({h: per[h]["G1"]["p"] for h in C.HORIZONS})
    for h in C.HORIZONS:
        g1 = per[h]["G1"]
        g1["holm"] = holm[h]
        g1["pass"] = bool(per[h]["evaluable"] and holm[h]["pass"])
    all4 = [h for h in C.HORIZONS if per[h]["evaluable"] and all(per[h][g]["pass"] for g in C.GATES)]
    g1_any = any(per[h]["G1"]["pass"] for h in C.HORIZONS)
    if all4:
        verdict = "CONFIRMED"
    elif g1_any:
        verdict = "NOT CONFIRMED"
    else:
        verdict = "KILLED"
    return {"per_horizon": per, "verdict": verdict, "all_four_at": all4}


# ----------------------------------------------------------------------------------------------------------------- report-only breakdowns
def breakdown(tr, key):
    rows = []
    for k in sorted({t[key] for t in tr}):
        s = [t for t in tr if t[key] == k]
        ok = [t for t in s if t["correct"] is not None]
        pz = pip_size(s[0]["pair"])
        rows.append({key: k, "n": len(s), "acc": float(np.mean([t["correct"] for t in ok])) if ok else float("nan"), "mean_net_bp": float(np.mean([t["net_bp"] for t in s])),
                     "mean_gross_pips": float(np.mean([t["gross"] for t in s]) / pz) if len({t["pair"] for t in s}) == 1 else float("nan"),
                     "mean_net_pips": float(np.mean([t["net"] for t in s]) / pz) if len({t["pair"] for t in s}) == 1 else float("nan")})
    return rows


def terciles(tr):
    ok = [t for t in tr if t["correct"] is not None and not np.isnan(t["p_hawkish"])]
    conf = np.array([t["p_hawkish"] if t["label"] == "hawkish" else 1 - t["p_hawkish"] for t in ok])
    if len(ok) < 3:
        return []
    q = np.quantile(conf, [1 / 3, 2 / 3])
    out = []
    for name, m in (("low", conf <= q[0]), ("mid", (conf > q[0]) & (conf <= q[1])), ("high", conf > q[1])):
        s = [t for t, f in zip(ok, m) if f]
        out.append({"tercile": name, "n": len(s), "acc": float(np.mean([t["correct"] for t in s])) if s else float("nan"), "mean_net_bp": float(np.mean([t["net_bp"] for t in s])) if s else float("nan")})
    return out


# ----------------------------------------------------------------------------------------------------------------- real run
def _sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load_inputs():
    os.environ.setdefault("AI_FOREX_DATA_DIR", "D:/ai_forex_bot/data/study17_demo")
    import bug30_recompute as b30
    import study27_asian_sweep as s27
    import study33_data as sd
    import study17_candlestick as s17
    b30.apply("fixed")
    frames = {}
    for pair in sorted(set(C.PAIR.values())):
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
    labels = list(csv.DictReader(open(os.path.join(RES, "labels.csv"), encoding="utf-8")))
    base = {(r["bank"], r["date"]): r["call"] for r in csv.DictReader(open(os.path.join(RES, "baseline.csv"), encoding="utf-8"))}
    return labels, base, frames, carry_fn, s27.cost_price


def run():
    out_json = os.path.join(RES, "gates.json")
    if os.path.exists(out_json):
        raise SystemExit("Study 35 gates.json exists: the holdout was already opened once; refusing to run again (log any bug in the bug log and report it).")
    labels, base, frames, carry_fn, cost_fn = load_inputs()
    grp = lambda *g: [r for r in labels if r["group"] in g]       # noqa: E731
    sets = {"primary": grp("scored"), "buffer_sensitivity": grp("scored", "buffer"), "contaminated_2022_23": grp("contaminated")}
    out = {"study": C.STUDY, "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip(),
           "labels_sha256": _sha(os.path.join(RES, "labels.csv")), "baseline_sha256": _sha(os.path.join(RES, "baseline.csv")), "sets": {}}
    all_trades = {}
    for name, evs in sets.items():
        tr = build_trades(evs, base, frames, carry_fn, cost_fn)
        res = evaluate_set(tr)
        res["n_events"] = len(evs)
        res["carry_missing"] = {h: int(sum(t["carry_missing"] for t in tr[h])) for h in C.HORIZONS}
        res["by_bank"] = {h: breakdown(tr[h], "bank") for h in C.HORIZONS}
        res["by_pair"] = {h: breakdown(tr[h], "pair") for h in C.HORIZONS}
        res["terciles"] = {h: terciles(tr[h]) for h in C.HORIZONS}
        res["label_share_hawkish"] = float(np.mean([r["binary"] == "hawkish" for r in evs]))
        out["sets"][name] = res
        all_trades[name] = tr
    # three-way run (report-only): neutral = no trade; the same statistics, no verdict is drawn from it
    tw = build_trades(sets["primary"], base, frames, carry_fn, cost_fn, label_key="three")
    out["three_way_report_only"] = {}
    for h in C.HORIZONS:
        okc = [t["correct"] for t in tw[h] if t["correct"] is not None]
        out["three_way_report_only"][h] = {"n_trades": len(tw[h]), "n_neutral": len(sets["primary"]) - len({(t["bank"], t["decision_date"]) for t in tw[h]}),
                                           "acc": float(np.mean(okc)) if okc else float("nan"), "mean_net_bp": float(np.mean([t["net_bp"] for t in tw[h]])) if tw[h] else float("nan")}
    json.dump(out, open(out_json, "w", encoding="utf-8"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(os.path.join(RES, "trades.csv"), "w", newline="", encoding="utf-8") as f:
        cols = ["set", "bank", "pair", "decision_date", "horizon", "label", "direction", "entry_date", "exit_date", "days_held", "gross", "spread", "commission", "fin", "net", "net_bp", "correct", "base_call", "base_correct", "carry_missing", "p_hawkish"]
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
