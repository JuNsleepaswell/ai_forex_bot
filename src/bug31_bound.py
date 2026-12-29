#!/usr/bin/env python3
"""
bug31_bound.py -- Bug #31 cheap bound: the execution study (Exp 1-5) on the CACHED published OOS predictions, restricted
to walk-forward test windows that start on or after a cut-off date.  No data are edited and no model is retrained: a
window's model depends only on its own training bars, so restricting the published OOS rows is identical to re-running
the study with those windows.  Experiment code is imported unchanged from execution_study.py; outputs go to
results/bug31/bound_<label>/ (the published results/execution_study/ files are never overwritten).

Cuts:  published = no restriction (reproduces the published verdicts from the same caches, as a baseline)
       A_2015-12 = test windows from 2015-12-01 (the owner's spec)
       B_clean   = test windows whose 8,640-bar training span starts after the 2014-11-24 clock switch
Usage: python src/bug31_bound.py <label> <cut ISO date | none>
"""
import io
import json
import os
import sys
import contextlib

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
os.chdir(REPO)
import execution_study as es  # noqa: E402

ORIG = es.OUT_DIR
SWITCH = pd.Timestamp("2014-11-24")


def _orig_dir(fn, *a, **k):
    cur = es.OUT_DIR
    es.OUT_DIR = ORIG
    try:
        return fn(*a, **k)
    finally:
        es.OUT_DIR = cur


def _cache_present(ticker, device="cpu") -> bool:
    h = es._config_hash(es.N_ESTIMATORS, device, es.GAP_MASK_MIN_H, None, None, None)
    return os.path.exists(os.path.join(ORIG, f"oos_cache_{ticker}_{h}.pkl"))


def main(label: str, cut: str, device: str = "cpu"):
    out = os.path.join(REPO, "results", "bug31", f"bound_{label}")
    os.makedirs(out, exist_ok=True)
    cutoff = None if cut.lower() == "none" else pd.Timestamp(cut)
    tickers = [t for t in es.ALL_TICKERS if os.path.exists(f"data/{t}_SUPER_dataset.csv")]
    missing = [t for t in tickers if not _cache_present(t, device)]
    assert not missing, f"no cached OOS data with the current config hash for {missing}: refusing to retrain"
    all_data, vols, info = [], {}, {}
    for t in tickers:
        o = _orig_dir(es._collect_oos, t, es.N_ESTIMATORS, True, device=device)
        v = _orig_dir(es._build_vol_forecast, t, True, device=device)
        if cutoff is not None:
            keep = np.asarray(o["timestamps"] >= cutoff)
            o = dict(o)
            for k in ("probas", "oos_df_pos"):
                o[k] = o[k][keep]
            o["timestamps"] = o["timestamps"][keep]
            if v is not None:
                vk = np.asarray(v["timestamps"] >= cutoff)
                v = {"timestamps": v["timestamps"][vk], "vol_fc": v["vol_fc"][vk], "rv21_back": v["rv21_back"][vk], "rv12_act": v["rv12_act"][vk]}
        info[t] = {"n_oos": int(len(o["timestamps"])), "first": str(o["timestamps"][0]) if len(o["timestamps"]) else None}
        all_data.append(o)
        if v is not None:
            vols[t] = v
    es.OUT_DIR = out
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        e1 = es.exp1_decay(all_data, es.N_ESTIMATORS)
        e2 = es.exp2_cost_sweep(all_data, e1["best_h"])
        e3 = es.exp3_conviction(all_data)
        e4 = es.exp4_vol_sizing(all_data, vols)
        e4b = es.exp4b_exposure_matched(all_data, vols)
        e5 = es.exp5_vol_regime(all_data, vols)
    open(os.path.join(out, "console.txt"), "w", encoding="utf-8").write(buf.getvalue())
    def slim(d):
        r = {}
        for k, v in d.items():
            if isinstance(v, (bool, int, float, str, np.integer, np.floating)) or v is None:
                r[k] = v.item() if hasattr(v, "item") else v
            elif isinstance(v, (list, tuple)) and len(v) < 40 and all(isinstance(x, (bool, int, float, str, np.integer, np.floating)) for x in v):
                r[k] = [x.item() if hasattr(x, "item") else x for x in v]
            elif isinstance(v, dict) and len(v) < 40 and all(isinstance(x, (bool, int, float, str, np.integer, np.floating, type(None))) for x in v.values()):
                r[k] = {str(a): (b.item() if hasattr(b, "item") else b) for a, b in v.items()}
        return r
    res = {"label": label, "cut": cut, "per_ticker": info, "e1": slim(e1), "e2": slim(e2), "e3": slim(e3), "e4": slim(e4), "e4b": slim(e4b), "e5": slim(e5)}
    json.dump(res, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(f"[{label}] done: " + ", ".join(f"{n}={'PASS' if r.get('passed') else 'FAIL'}" for n, r in (("e1", e1), ("e2", e2), ("e3", e3), ("e4", e4), ("e4b", e4b), ("e5", e5))))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], *(sys.argv[3:4]))
