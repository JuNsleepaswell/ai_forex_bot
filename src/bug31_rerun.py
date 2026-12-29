#!/usr/bin/env python3
"""
bug31_rerun.py -- rerun Exp 2, Exp 2b and Exp 4b of the execution study on the clock-corrected data (data/bug31_corrected/).
Run from anywhere; it changes into data/bug31_corrected/ so that execution_study.py's relative 'data/{ticker}_SUPER_dataset.csv'
and 'results/execution_study/' resolve there (originals untouched).  Exp 1 is computed only as the input of Exp 2 / 2b (best horizon).
DJI30 / NDX100 (2019+, unaffected) reuse their published OOS caches, copied into the corrected tree.
"""
import glob
import json
import os
import shutil
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(REPO, "data", "bug31_corrected")
sys.path.insert(0, os.path.join(REPO, "src"))
os.chdir(ROOT)
import execution_study as es  # noqa: E402

os.makedirs(es.OUT_DIR, exist_ok=True)
for t in es.EXP2B_INDEX_TICKERS:
    shutil.copy(os.path.join(REPO, "data", f"{t}_SUPER_dataset.csv"), os.path.join("data", f"{t}_SUPER_dataset.csv"))
    for f in glob.glob(os.path.join(REPO, "results", "execution_study", f"*cache_{t}_*.pkl")):
        shutil.copy(f, es.OUT_DIR)

tickers = [t for t in es.ALL_TICKERS if os.path.exists(f"data/{t}_SUPER_dataset.csv")]
print("tickers:", tickers, flush=True)
all_data = [o for o in (es._collect_oos(t, es.N_ESTIMATORS, True, device="cpu") for t in tickers) if o is not None]
vols = {t: v for t in tickers if (v := es._build_vol_forecast(t, True, device="cpu")) is not None}
e1 = es.exp1_decay(all_data, es.N_ESTIMATORS)
e2 = es.exp2_cost_sweep(all_data, e1["best_h"])
idx_data = []
for t in es.EXP2B_INDEX_TICKERS:
    if os.path.exists(f"data/{t}_SUPER_dataset.csv"):
        o = es._collect_oos(t, es.N_ESTIMATORS, True, device="cpu", gap_min_h=es.INDEX_GAP_MASK_H)
        if o is not None:
            idx_data.append(o)
e2b = es.exp2b_fine_breakeven(all_data, e1["best_h"], es.N_ESTIMATORS, True, device="cpu", extra_data=idx_data)
e4b = es.exp4b_exposure_matched(all_data, vols)


def slim(d):
    r = {}
    for k, v in d.items():
        if isinstance(v, (bool, int, float, str, np.integer, np.floating)) or v is None:
            r[k] = v.item() if hasattr(v, "item") else v
        elif isinstance(v, dict) and len(v) < 40 and all(isinstance(x, (bool, int, float, str, np.integer, np.floating, type(None))) for x in v.values()):
            r[k] = {str(a): (b.item() if hasattr(b, "item") else b) for a, b in v.items()}
        elif isinstance(v, (list, tuple)) and len(v) < 40 and all(isinstance(x, (bool, int, float, str, np.integer, np.floating)) for x in v):
            r[k] = [x.item() if hasattr(x, "item") else x for x in v]
    return r


json.dump({"e1_input_only": slim(e1), "e2": slim(e2), "e2b": slim(e2b), "e4b": slim(e4b)},
          open(os.path.join(es.OUT_DIR, "bug31_rerun_results.json"), "w"), indent=1, default=str)
print("RERUN DONE e2=%s e2b=%s e4b=%s" % (e2.get("passed"), e2b.get("passed"), e4b.get("passed")), flush=True)
