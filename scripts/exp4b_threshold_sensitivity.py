"""
Exp 4b threshold sensitivity -- GAP_MASK_MIN_H at 150/200/250/300h.

Gap analysis showed:
  NZDCAD gaps > 100h: 430h (Jan 2012), 445h (Nov 2012), 217h (Mar 2017)
  US500  gaps > 100h: 1324h (Sep 2025)

This means:
  threshold 150h = 200h  (all 3 NZDCAD + US500 gap masked; 200 bars removed)
  threshold 250h = 300h  (217h gap NOT masked; 150 bars removed)

Only two distinct data scenarios exist. This script runs the 250h case by
re-computing NZDCAD OOS with the 217h gap unmasked, then re-running Exp 4b.
Other tickers are loaded from the c03736ca cache (unaffected -- no gaps > 150h).

Usage:
  cd D:\\ai_forex_bot
  python scripts/exp4b_threshold_sensitivity.py
"""

import os, sys, pickle
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import execution_study as es

CACHE_DIR = os.path.join(REPO, "results", "execution_study")
HASH_200  = "c03736ca"   # 200h baseline

THRESHOLDS = [150, 200, 250, 300]

# ---------------------------------------------------------------------------
# Gap data (computed once from SUPER datasets)
# ---------------------------------------------------------------------------
NZDCAD_GAPS = [430.0, 445.0, 217.0]  # hours -- all gaps > 100h
US500_GAPS  = [1324.0]

def bars_removed(gaps: list, thr: float, max_lb: int) -> int:
    return sum(1 for h in gaps if h > thr) * max_lb

# ---------------------------------------------------------------------------
# Load all caches for a given hash
# ---------------------------------------------------------------------------
def load_all_oos(hash_: str) -> list:
    result = []
    for ticker in es.ALL_TICKERS:
        path = os.path.join(CACHE_DIR, f"oos_cache_{ticker}_{hash_}.pkl")
        if not os.path.exists(path):
            print(f"  [MISSING] {path}")
            continue
        with open(path, "rb") as f:
            result.append(pickle.load(f))
    return result

# ---------------------------------------------------------------------------
# Run NZDCAD OOS at a given GAP_MASK_MIN_H without touching the global cache
# ---------------------------------------------------------------------------
def run_nzdcad_at_threshold(gap_min_h: float) -> dict | None:
    print(f"  Re-running NZDCAD with GAP_MASK_MIN_H={gap_min_h}h ...")
    orig = es.GAP_MASK_MIN_H
    es.GAP_MASK_MIN_H = gap_min_h
    try:
        result = es._collect_oos(
            "NZDCAD", es.N_ESTIMATORS, use_cache=False,
            device="cpu", n_jobs=es.N_JOBS,
        )
    finally:
        es.GAP_MASK_MIN_H = orig
    return result

# ---------------------------------------------------------------------------
# Main sensitivity loop
# ---------------------------------------------------------------------------
def main():
    print("=" * 70)
    print("Exp 4b threshold sensitivity (GAP_MASK_MIN_H)")
    print("=" * 70)

    # 1. Report bars removed per threshold
    print("\nBars removed per threshold (max_lookback=50 for both tickers):")
    print(f"  {'Threshold':>10}  {'NZDCAD':>10}  {'US500':>10}  {'Total':>10}")
    max_lb = 50  # actual max_lb for both tickers (8 features)
    for thr in THRESHOLDS:
        nz = bars_removed(NZDCAD_GAPS, thr, max_lb)
        u5 = bars_removed(US500_GAPS,  thr, max_lb)
        print(f"  {thr:>10}h  {nz:>10}  {u5:>10}  {nz+u5:>10}")

    print("\nNote: 150h == 200h and 250h == 300h (same gaps masked). "
          "Two distinct scenarios exist.")

    # 2. Baseline: 200h (c03736ca cache)
    print(f"\n--- Baseline 200h (hash={HASH_200}) ---")
    all_data_200 = load_all_oos(HASH_200)
    vol_casts_200 = {}
    for ticker in es.ALL_TICKERS:
        vpath = os.path.join(CACHE_DIR, f"vol_cache_{ticker}_{HASH_200}.pkl")
        if os.path.exists(vpath):
            with open(vpath, "rb") as f:
                vol_casts_200[ticker] = pickle.load(f)
    e4b_200 = es.exp4b_exposure_matched(all_data_200, vol_casts_200)
    sp1_200 = e4b_200.get("sp_sh_deltas", {}).get("Sub-period 1", float("nan"))
    print(f"  SP1 delta: {sp1_200:+.4f}  (gate={es.GATE_E4B_DELTA})")
    print(f"  Pass: {e4b_200.get('passed')}  "
          f"sub-period wins: {e4b_200.get('sp_wins', '?')}/3")

    # 3. 250h scenario: re-run NZDCAD with GAP_MASK_MIN_H=250h
    print(f"\n--- 250h threshold (217h NZDCAD gap NOT masked) ---")
    nzdcad_250 = run_nzdcad_at_threshold(250.0)
    if nzdcad_250 is None:
        print("  NZDCAD run failed -- skip 250h result")
        return

    # Build combined data: replace NZDCAD entry
    all_data_250 = [d for d in all_data_200 if d["ticker"] != "NZDCAD"]
    all_data_250.append(nzdcad_250)
    # Re-use cached vol forecasts (other tickers unaffected; NZDCAD vol forecast
    # changes slightly but vol_casts are keyed by ticker -- replace NZDCAD)
    vol_casts_250 = dict(vol_casts_200)  # shallow copy

    # Re-run vol forecast for NZDCAD at 250h threshold
    print(f"  Re-running NZDCAD vol forecast at 250h ...")
    orig_gm = es.GAP_MASK_MIN_H
    es.GAP_MASK_MIN_H = 250.0
    try:
        vf_nzdcad = es._build_vol_forecast("NZDCAD", use_cache=False, device="cpu")
    except Exception as ex:
        print(f"  Vol forecast failed: {ex}. Using 200h vol forecast.")
        vf_nzdcad = vol_casts_200.get("NZDCAD")
    finally:
        es.GAP_MASK_MIN_H = orig_gm

    if vf_nzdcad is not None:
        vol_casts_250["NZDCAD"] = vf_nzdcad

    e4b_250 = es.exp4b_exposure_matched(all_data_250, vol_casts_250)
    sp1_250 = e4b_250.get("sp_sh_deltas", {}).get("SP1", float("nan"))
    print(f"  SP1 delta: {sp1_250:+.4f}  (gate={es.GATE_E4B_DELTA})")
    print(f"  Pass: {e4b_250.get('passed')}  "
          f"sub-period wins: {e4b_250.get('sp_wins', '?')}/3")

    # 4. Summary table
    print("\n" + "=" * 70)
    print("Summary")
    print("=" * 70)
    print(f"  {'Threshold':>10}  {'Bars removed':>14}  {'SP1 delta':>12}  {'Gate':>8}  {'Verdict':>10}")
    results = [
        (150, 200, sp1_200, e4b_200.get("passed")),
        (200, 200, sp1_200, e4b_200.get("passed")),
        (250, 150, sp1_250, e4b_250.get("passed")),
        (300, 150, sp1_250, e4b_250.get("passed")),
    ]
    for thr, nbars, sp1, passed in results:
        verdict = "PASS" if passed else "FAIL"
        note = "(same as 150h)" if thr == 200 else "(same as 250h)" if thr == 300 else ""
        print(f"  {thr:>10}h  {nbars:>14}  {sp1:>+12.4f}  "
              f"{es.GATE_E4B_DELTA:>8}  {verdict:>10}  {note}")


if __name__ == "__main__":
    main()
