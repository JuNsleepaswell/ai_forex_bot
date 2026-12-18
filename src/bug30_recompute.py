#!/usr/bin/env python3
"""
bug30_recompute.py -- recompute every result that used the wrong Study 13a cost (Bug #30), ORIGINAL (frozen constants, as published) vs CORRECTED, side by side.

Frozen study files are NOT edited.  Each stage runs the unchanged study code twice in one process: once with the published constants (a reproduction check against the saved results) and once with the
corrected cost inputs applied IN PLACE (the study modules' cost dicts mutated, and Study 27's cost_price swapped for a spread-only version).  Frozen RULES (gates, thresholds, signal logic, the 5%
cost budget, MIN_TRADES) are untouched; only the cost inputs change.

Usage:  python src/bug30_recompute.py <stage>      stages: s17 s18 s27 s33 hurdle s29 s34
Output: results/bug30/raw_<stage>.json (derived statistics only; no prices).
"""
import json
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
sys.path.insert(0, SRC)
OUT = os.path.join(REPO, "results", "bug30")
DATA = os.environ.get("AI_FOREX_DATA_DIR", os.path.join(REPO, "data", "study17_demo"))
os.environ["AI_FOREX_DATA_DIR"] = DATA
PRED = os.environ.get("S34_PRED", "")


def costs() -> dict:
    import bug30_cost_fix as b
    return b.study_cost_dicts(DATA)


def apply(mode: str) -> None:
    """mode 'orig' -> published constants; 'fixed' -> corrected cost inputs (in place)."""
    import study17_candlestick as s17
    import study18_cnn_raw as s18
    import study27_asian_sweep as s27
    c = costs()
    rt = c["rt_incl_commission_old"] if mode == "orig" else c["rt_incl_commission"]
    for d in (s17.RT_COST_POINTS, s18.RT_COST_POINTS, s27.RT_COST_POINTS):
        d.update(rt)
    s18.COST_PIPS.update({k: s18.RT_COST_POINTS[k] / s18.PIP_POINTS for k in s18.INSTRUMENTS})
    if mode == "orig":
        if hasattr(s27, "_orig_cost_price"):
            s27.cost_price = s27._orig_cost_price
        return
    if not hasattr(s27, "_orig_cost_price"):
        s27._orig_cost_price = s27.cost_price
    so = c["spread_only"]

    def cost_price_fixed(tk, entry):
        spread = so[tk] * s27.POINT_SIZE[tk]                       # 13a median SPREAD only (13a's RT figure already contained a $5 commission)
        comm = s27.COMMISSION_USD_PER_LOT_RT / s27.LOT_UNITS[tk] * (entry if tk in s27.QUOTE_NOT_USD else 1.0)
        return spread + comm, spread, comm
    s27.cost_price = cost_price_fixed


def jd(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp,)):
        return str(o)
    return str(o)


def save(stage: str, obj: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    json.dump(obj, open(os.path.join(OUT, f"raw_{stage}.json"), "w", encoding="utf-8"), indent=1, default=jd)
    print(f"saved raw_{stage}.json", flush=True)


# ------------------------------------------------------------------------------------------------ Study 17
def _g17(r: dict) -> dict:
    ev = r["eval"]
    return {"gates": {k: {"value": v["value"], "pass": v["pass"]} for k, v in ev["gates"].items()}, "gross_sharpe": ev["gross_sharpe"], "net_sharpe": ev["net_sharpe"], "killed": ev["killed"],
            "pnl": r["pnl"], "gold_trades": int(r["counts"]["XAUUSD"][0] + r["counts"]["XAUUSD"][1])}


def stage_s17() -> None:
    import study17_candlestick as s17
    h1s = {t: s17.load_bars(t, "H1") for t in s17.INSTRUMENTS}
    d1s = {t: s17.load_bars(t, "D1") for t in s17.INSTRUMENTS}
    carry_sig, mk, _ = s17.load_financing()
    out = {"saved": json.load(open(os.path.join(REPO, "results", "study17", "results.json")))["eval"]["gates"]}
    for mode in ("orig", "fixed"):
        apply(mode)
        out[mode] = _g17(s17.run_study(h1s, d1s, carry_sig, mk))
        print(mode, out[mode]["gates"], flush=True)
    save("s17", out)


# ------------------------------------------------------------------------------------------------ Study 18
def _g18(ev: dict) -> dict:
    g = ev["gates"]
    return {"S1": {"n_pass": g["S1"]["value"], "pass": g["S1"]["pass"], "per_instrument": {t: {"edge": v["edge_pips"], "cost": v["cost_pips"], "pass": v["pass"]} for t, v in g["S1"]["per_instrument"].items()}},
            "S2": {"value": g["S2"]["value"], "pass": g["S2"]["pass"]}, "S3": {"value": g["S3"]["value"], "pass": g["S3"]["pass"]}, "S4": {"value": g["S4"]["value"], "pass": g["S4"]["pass"], "p95": g["S4"]["null_p95"]},
            "killed": ev["killed"], "gross_sharpe": ev["gross_sharpe"], "net_sharpe": ev["net_sharpe"]}


def stage_s18() -> None:
    import pickle
    import study17_candlestick as s17
    import study18_cnn_raw as s18
    D = pickle.load(open(PRED, "rb"))
    h1s = {t: s18.load_bars(t, "H1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
    h4s = {t: s18.load_h4(t, s18.DATA_DIR) for t in s18.INSTRUMENTS}
    d1s = {t: s18.load_bars(t, "D1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
    S_by = {t: s18.build_samples(t, h1s[t], h4s[t], d1s[t]) for t in s18.INSTRUMENTS}
    carry_sig, mk, _ = s18.load_financing()
    saved = json.load(open(os.path.join(REPO, "results", "study18", "results.json")))
    out = {"saved_cnn": {"S1": saved["eval"]["gates"]["S1"]["value"], "S2": saved["eval"]["gates"]["S2"]["value"], "S4": saved["eval"]["gates"]["S4"]["value"]}}
    for mode in ("orig", "fixed"):
        apply(mode)
        r = s18.run_study(S_by, D["res"], carry_sig, mk)
        out[mode] = {"cnn": _g18(r["eval"]), "xgb": _g18(r["eval_xgb"])}
        print(mode, {m: {k: out[mode][m][k] for k in ("S1", "S2", "S3", "S4")} for m in ("cnn", "xgb")}, flush=True)
    save("s18", out)


# ------------------------------------------------------------------------------------------------ Study 27
def _g27(res: dict) -> dict:
    o = {}
    for name, t in res["tests"].items():
        o[name] = {"n": t["n_trades"], "verdict": t["verdict"], "killed_by": t["killed_by"], "mean_gross": t.get("mean_gross"), "mean_cost": t.get("mean_cost"), "mean_net": t["stats"]["mean"], "net_sharpe": t["gates"]["G2"]["net_sharpe"],
                   "gates": {g: {"pass": v["pass"], **{k: x for k, x in v.items() if k in ("mean", "t", "net_sharpe", "n_positive", "net_sharpe_recent", "null_p95", "pctile")}} for g, v in t["gates"].items()},
                   "per_instrument": {k: {"n": v.get("n"), "mean": v.get("mean"), "mean_cost": v.get("mean_cost"), "mean_gross": v.get("mean_gross")} for k, v in t["per_instrument"].items()}}
    return o


def stage_s27() -> None:
    import study17_candlestick as s17
    import study27_asian_sweep as s27
    h1s = {t: s27.load_bars(t, "H1") for t in s27.INSTRUMENTS}
    d1s = {t: s27.load_bars(t, "D1") for t in s27.INSTRUMENTS}
    carry_sig, mk, _ = s17.load_financing()
    saved = json.load(open(os.path.join(REPO, "results", "study27", "results.json")))
    out = {"saved": {k: {"verdict": v["verdict"], "n": v["n_trades"]} for k, v in saved["tests"].items()}}
    for mode in ("orig", "fixed"):
        apply(mode)
        res = s27.run_all(h1s, d1s, carry_sig, mk, s17, None, validate=False)
        out[mode] = _g27(res)
        print(mode, {k: (v["n"], v["verdict"], v["killed_by"], round(v["mean_net"], 6)) for k, v in out[mode].items()}, flush=True)
    save("s27", out)


# ------------------------------------------------------------------------------------------------ Study 33
def _stats33(res: dict) -> dict:
    return {c: {k: (v if not isinstance(v, (dict, list)) else None) for k, v in res[c]["stats"].items()} for c in res if not c.startswith("_")}


def stage_s33() -> None:
    import study33_data as sd
    import study33_swing_search as m
    frames, ctx = sd.load_all(), m.load_ctx()
    out = {}
    for mode in ("orig", "fixed"):
        apply(mode)
        o = {"HOLDOUT": {}, "DEV": {}}
        for win in ("HOLDOUT", "DEV"):
            res = m.evaluate(win, frames, ctx)
            p_by, m_by = {}, {}
            for c in m.CANDIDATES:
                ev = res[c]["stats"]["trades"] >= m.MIN_TRADES_HOLDOUT
                p_by[c] = res[c]["boot"]["p"] if ev else 1.0
                m_by[c] = res[c]["boot"]["mean"] if ev else float("-inf")
            g1 = m.holm5(p_by, m_by)
            gates = {c: m.gate_rows(res[c], g1[c]) for c in m.CANDIDATES}
            verd = {c: ("KILLED" if res[c]["stats"]["trades"] < m.MIN_TRADES_HOLDOUT else m.verdict(gates[c])) for c in m.CANDIDATES}
            o[win] = {"stats": _stats33(res), "gates": {c: {g: {"pass": bool(ok), "value": v, "threshold": t} for g, (ok, v, t) in gates[c].items()} for c in m.CANDIDATES}, "verdict": verd,
                      "rejections": {c: {"|".join(map(str, k)): v for k, v in res[c]["rejections"].items() if k[0] in m.FX_PAIRS} for c in m.CANDIDATES}}
        o["gold"] = {}
        for budget in (True, False):
            for win in ("HOLDOUT", "DEV"):
                r = m.evaluate(win, frames, ctx, tickers=(sd.GOLD,), budget=budget, with_null=False)
                o["gold"][f"{win}_{'budget' if budget else 'nobudget'}"] = {"stats": _stats33(r), "rejections": {c: {"|".join(map(str, k)): v for k, v in r[c]["rejections"].items()} for c in m.CANDIDATES}}
        out[mode] = o
        print(mode, o["HOLDOUT"]["verdict"], flush=True)
    save("s33", out)


# ------------------------------------------------------------------------------------------------ hurdle table
def stage_hurdle() -> None:
    import hurdle_table as h
    import study17_candlestick as s17
    carry_sig, mk, _ = s17.load_financing()
    out = {}
    for mode in ("orig", "fixed"):
        apply(mode)
        rows = []
        for t in s17.INSTRUMENTS:
            if t != "XAUUSD":
                continue
            h1 = h.load_ohlc(t, "H1", DATA)
            h4 = h.load_ohlc(t, "H4", DATA)
            d1 = h.load_ohlc(t, "D1", DATA)
            rows += h.instrument_rows(t, h1, h4, d1, carry_sig, mk)
        df = h.finish(rows)
        out[mode] = json.loads(df.to_json(orient="records"))
        print(mode, df[["instrument", "horizon", "cost_rt_pips", "p_be", "years_needed"]].to_string() if "p_be" in df.columns else df.columns.tolist(), flush=True)
    save("hurdle", out)


def stage_hurdle_write() -> None:
    """Regenerate results/hurdle_table/* with the corrected gold cost (the hurdle table is a descriptive, auto-generated artefact; the original stays in git history)."""
    import hurdle_table as h
    apply("fixed")
    h.main()


# ------------------------------------------------------------------------------------------------ overwrite the published results with the corrected runs
def _note() -> str:
    import bug30_cost_fix as b
    return b.BUG30_NOTE


def _add_note_json(path: str, key_path=()) -> None:
    d = json.load(open(path, encoding="utf-8"))
    d["bug30_note"] = _note()
    json.dump(d, open(path, "w", encoding="utf-8"), indent=1, default=float)


def stage_write_s17() -> None:
    import study17_candlestick as s17
    apply("fixed")
    base = s17.render
    s17.render = lambda out: base({**out, "bug30_note": _note()})
    s17.main()
    _add_note_json(os.path.join(REPO, "results", "study17", "results.json"))


def stage_write_s27() -> None:
    import study27_asian_sweep as s27
    apply("fixed")
    base = s27.render
    s27.render = lambda r: base({**r, "bug30_note": _note()})
    s27.main()
    _add_note_json(os.path.join(REPO, "results", "study27", "results.json"))


def stage_write_s18() -> None:
    """Study 18's main() would retrain; use the regenerated predictions (the 'original' run reproduced the published gates exactly)."""
    import pickle
    import study18_cnn_raw as s18
    os.chdir(REPO)
    apply("fixed")
    D = pickle.load(open(PRED, "rb"))
    h1s = {t: s18.load_bars(t, "H1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
    h4s = {t: s18.load_h4(t, s18.DATA_DIR) for t in s18.INSTRUMENTS}
    d1s = {t: s18.load_bars(t, "D1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
    S_by = {t: s18.build_samples(t, h1s[t], h4s[t], d1s[t]) for t in s18.INSTRUMENTS}
    carry_sig, mk, _ = s18.load_financing()
    r = s18.run_study(S_by, D["res"], carry_sig, mk)
    o = s18.to_out(r)
    o["bug30_note"] = _note()
    out = os.path.join(REPO, s18.OUT_DIR)
    json.dump(o, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1, default=float)
    cols = {f"cnn_gross_s{s}": r["cnn"]["stats"]["gross"][s] for s in range(len(s18.SEEDS))}
    cols.update({f"cnn_net_s{s}": r["cnn"]["stats"]["net"][s] for s in range(len(s18.SEEDS))})
    cols.update({f"xgb_gross_s{s}": r["xgb"]["stats"]["gross"][s] for s in range(len(s18.SEEDS))})
    pd.DataFrame(cols, index=r["idx"]).to_csv(os.path.join(out, "daily_returns.csv"))
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(s18.render(o))
    print(s18.verdict_text(r["eval"]))


def stage_write_s29() -> None:
    """R1 (the cost-dependent gate) is recomputed from the saved per-instrument gross edges.  The fleet NET Sharpe row needs the retrained window models (not on disk) and is NOT recomputed; it is report-only."""
    import study18_cnn_raw as s18
    import study29_recency as s29
    c = costs()
    new = {k: v / s18.PIP_POINTS for k, v in c["rt_incl_commission"].items()}
    out = os.path.join(REPO, "results", "study29")
    p1 = json.load(open(os.path.join(out, "part1.json"), encoding="utf-8"))
    p2 = json.load(open(os.path.join(out, "part2.json"), encoding="utf-8"))
    for w, v in p2["windows"].items():
        per = v["R1"]["per_instrument"]
        for t, x in per.items():
            x["cost_pips"] = new[t]
            x["pass"] = bool(np.isfinite(x["edge_pips"]) and x["n_trades"] >= s29.GATE_R1_MIN_TRADES and x["edge_pips"] > new[t])
        v["R1"]["value"] = int(sum(x["pass"] for x in per.values()))
        v["R1"]["pass"] = bool(v["R1"]["value"] >= s29.GATE_R1_MIN_INSTRUMENTS)
        v["pass"] = bool(v["R1"]["pass"] and v["R2"]["pass"])
    p2["any_pass"] = bool(any(v["pass"] for v in p2["windows"].values()))
    p2["bug30_note"] = _note() + "; R1 recomputed from the saved per-instrument gross edges; the fleet net-Sharpe row still reflects the original costs (recomputing it needs the retrained window models, not on disk; it is report-only)"
    json.dump(p2, open(os.path.join(out, "part2.json"), "w", encoding="utf-8"), indent=1, default=float)
    json.dump({"part1": p1, "part2": p2}, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(s29.render(p1, p2))
    print(s29.readme_status(REPO))


# ------------------------------------------------------------------------------------------------ Study 29 (R1 only; R2 and the accuracy are cost-free)
def stage_s29() -> None:
    d = json.load(open(os.path.join(REPO, "results", "study29", "results.json")))
    import study18_cnn_raw as s18
    c = costs()
    old = {k: v / s18.PIP_POINTS for k, v in c["rt_incl_commission_old"].items()}
    new = {k: v / s18.PIP_POINTS for k, v in c["rt_incl_commission"].items()}
    out = {"cost_pips_old": old, "cost_pips_new": new, "windows": {}}
    for w, v in d["part2"]["windows"].items():
        r1 = v["R1"]
        per = r1.get("per_instrument") or r1.get("per") or {}
        out["windows"][w] = {"R1_saved": {k: r1[k] for k in r1 if not isinstance(r1[k], (dict, list))}, "R1_keys": list(r1.keys()), "per": per}
    save("s29", out)


# ------------------------------------------------------------------------------------------------ Study 34 context (gold rows of the selective-prediction check)
def stage_s34() -> None:
    import pickle
    import study17_candlestick as s17
    import study18_cnn_raw as s18
    D = pickle.load(open(PRED, "rb"))
    res, meta = D["res"], D["meta"]
    carry_sig, mk, _ = s17.load_financing()
    ks = sorted({w["k"] for m in res.values() for t in m for w in m[t]["win"]})
    sel = set(ks[: (len(ks) + 1) // 2])
    out = {}
    for mode in ("orig", "fixed"):
        apply(mode)
        o = {}
        for model in ("xgb", "cnn"):
            for t in ("XAUUSD", "GBPUSD"):
                r = res[model][t]
                M = meta[t]
                kk = np.repeat([w["k"] for w in r["win"]], [w["n_test"] for w in r["win"]])
                is_sel = np.isin(kk, list(sel))
                idx = r["idx"]
                pip = s18.POINT_SIZE[t] * 10
                rows = []
                for s in range(r["p"].shape[0]):
                    p = r["p"][s]
                    d = np.sign(p - 0.5)
                    ok = is_sel & (d != 0)
                    ii = idx[np.flatnonzero(ok)]
                    tr = pd.DataFrame({"ticker": t, "direction": d[ok], "entry_time": M["entry_time"][ii], "exit_ts": M["exit_ts"][ii], "entry_open": M["entry_open"][ii], "exit_close": M["exit_close"][ii], "size": M["size"][ii]})
                    pt = s18.price_trades(tr, carry_sig, mk)
                    fin = (pt["fin"] / pt["size"] * pt["entry_open"] / pip).to_numpy()
                    gross, cost = pt["gross_pips"].to_numpy(), pt["cost_pips"].to_numpy()
                    net = gross - cost + fin
                    correct = (d[ok] > 0) == (M["y"][ii] == 1)
                    move = np.abs(M["exit_close"][ii] - M["entry_open"][ii]) / pip
                    conf = np.abs(p[ok] - 0.5)
                    for q in (1.0, 0.1, 0.01):
                        m = conf >= (-np.inf if q == 1.0 else np.quantile(conf, 1 - q))
                        a = correct[m].mean()
                        rows.append({"q": q, "n": int(m.sum()), "acc": a, "gross": gross[m].mean(), "net": net[m].mean(), "cost_c": (cost[m] - fin[m]).mean(), "move": move[m].mean()})
                df = pd.DataFrame(rows).groupby("q").median()
                df["p_be"] = 0.5 + df.cost_c / (2 * df.move)
                o[f"{model}_{t}"] = json.loads(df.reset_index().to_json(orient="records"))
        out[mode] = o
    save("s34", out)


if __name__ == "__main__":
    {"s17": stage_s17, "s18": stage_s18, "s27": stage_s27, "s33": stage_s33, "hurdle": stage_hurdle, "hurdle_write": stage_hurdle_write, "write_s17": stage_write_s17, "write_s18": stage_write_s18, "write_s27": stage_write_s27, "write_s29": stage_write_s29, "s29": stage_s29, "s34": stage_s34}[sys.argv[1]]()
