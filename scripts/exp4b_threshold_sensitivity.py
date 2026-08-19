"""
Exp 4b threshold sensitivity -- GAP_MASK_MIN_H at 150/200/250/300/500/1000/1400h.

Gap inventory (only tickers with gaps > 100h):
  NZDCAD: 430h (Jan 2012, OOS pos ~3190), 445h (Nov 2012, OOS pos ~8109), 217h (Mar 2017, OOS pos ~34735)
  US500:  1324h (Jul-Sep 2025, OOS pos ~48344)

Distinct data scenarios:
  A  150h = 200h : NZDCAD 3 gaps + US500 1 gap = 200 bars removed
  B  250h = 300h : NZDCAD 2 gaps + US500 1 gap = 150 bars removed  (217h drops out)
  C  500h = 1000h: NZDCAD 0 gaps + US500 1 gap =  50 bars removed  (all NZDCAD drop out)
  D  1400h       : nothing masked                =   0 bars removed  (US500 1324h < 1400h)

Scenario C is discriminating: isolates whether NZDCAD masking drives SP1.
Scenario D is the control: should reproduce pre-masking +0.145.

Scenarios A/B require re-running NZDCAD OOS (done in previous session for B).
Scenarios C/D can use existing caches:
  - For C: 6b97d016 NZDCAD (no masking) + c03736ca US500 (50 bars masked) + c03736ca others
  - For D: 6b97d016 NZDCAD + 6b97d016 US500 + c03736ca others (= pre-masking control)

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
HASH_MASKED   = "c03736ca"   # 200h baseline (all 4 gaps masked)
HASH_UNMASKED = "6b97d016"   # pre-masking (no gaps masked)

NZDCAD_GAPS = [430.0, 445.0, 217.0]
US500_GAPS  = [1324.0]
MAX_LB = 50


def bars_removed(gaps, thr):
    return sum(1 for h in gaps if h > thr) * MAX_LB


def _load_oos(ticker, hash_):
    path = os.path.join(CACHE_DIR, f"oos_cache_{ticker}_{hash_}.pkl")
    if not os.path.exists(path):
        print(f"  [MISSING] {path}")
        return None
    with open(path, "rb") as f:
        return pickle.load(f)


def _load_vol(ticker, hash_):
    path = os.path.join(CACHE_DIR, f"vol_cache_{ticker}_{hash_}.pkl")
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return pickle.load(f)


def _build_dataset(nzdcad_hash, us500_hash):
    """Assemble all_data and vol_casts from per-ticker caches.

    Other 13 tickers always use HASH_MASKED (they have no gaps > any threshold,
    so their data is identical across all scenarios).
    """
    all_data = []
    vol_casts = {}
    for ticker in es.ALL_TICKERS:
        if ticker == "NZDCAD":
            h = nzdcad_hash
        elif ticker == "US500":
            h = us500_hash
        else:
            h = HASH_MASKED
        oos = _load_oos(ticker, h)
        if oos is not None:
            all_data.append(oos)
        vf = _load_vol(ticker, h)
        if vf is not None:
            vol_casts[ticker] = vf
    return all_data, vol_casts


def run_nzdcad_at_threshold(gap_min_h):
    print(f"  Re-running NZDCAD OOS with GAP_MASK_MIN_H={gap_min_h}h ...")
    orig = es.GAP_MASK_MIN_H
    es.GAP_MASK_MIN_H = gap_min_h
    try:
        oos = es._collect_oos("NZDCAD", es.N_ESTIMATORS, use_cache=False,
                              device="cpu", n_jobs=es.N_JOBS)
        vf = es._build_vol_forecast("NZDCAD", use_cache=False, device="cpu")
    except Exception as ex:
        print(f"  NZDCAD run failed: {ex}")
        oos, vf = None, None
    finally:
        es.GAP_MASK_MIN_H = orig
    return oos, vf


def run_exp4b_silent(all_data, vol_casts):
    """Run exp4b_exposure_matched with stdout suppressed for brevity."""
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = es.exp4b_exposure_matched(all_data, vol_casts)
    return result, buf.getvalue()


def extract_sp1(e4b):
    sp_deltas = e4b.get("sp_sh_deltas", {})
    return sp_deltas.get("Sub-period 1", float("nan"))


def main():
    print("=" * 70)
    print("Exp 4b extended threshold sensitivity (GAP_MASK_MIN_H)")
    print("=" * 70)

    # -----------------------------------------------------------------------
    # Bars-removed table
    # -----------------------------------------------------------------------
    print("\nBars removed per threshold (max_lookback=50):")
    print(f"  {'Threshold':>10}  {'NZDCAD':>8}  {'US500':>8}  {'Total':>8}  {'Scenario':>12}")
    all_thresholds = [150, 200, 250, 300, 500, 1000, 1400]
    for thr in all_thresholds:
        nz = bars_removed(NZDCAD_GAPS, thr)
        u5 = bars_removed(US500_GAPS, thr)
        if thr in (150, 200):
            sc = "A"
        elif thr in (250, 300):
            sc = "B"
        elif thr in (500, 1000):
            sc = "C"
        else:
            sc = "D"
        print(f"  {thr:>10}h  {nz:>8}  {u5:>8}  {nz+u5:>8}  {sc:>12}")

    print("\nDistinct data scenarios:")
    print("  A (150h=200h): NZDCAD 3 gaps + US500 1 gap -- 200 bars removed")
    print("  B (250h=300h): NZDCAD 2 gaps + US500 1 gap -- 150 bars removed")
    print("  C (500h=1000h): NZDCAD 0 gaps + US500 1 gap -- 50 bars removed  [DISCRIMINATING]")
    print("  D (1400h):      nothing masked               --  0 bars removed  [CONTROL]")

    results = {}  # scenario -> (sp1_delta, passed, sp_wins)

    # -----------------------------------------------------------------------
    # Scenario A (200h baseline -- already computed; load from cache)
    # -----------------------------------------------------------------------
    print(f"\n--- Scenario A: 200h baseline (hash={HASH_MASKED}) ---")
    all_data_A, vol_casts_A = _build_dataset(HASH_MASKED, HASH_MASKED)
    e4b_A, _ = run_exp4b_silent(all_data_A, vol_casts_A)
    sp1_A = extract_sp1(e4b_A)
    results["A"] = (sp1_A, e4b_A.get("passed"), e4b_A.get("sp_wins"))
    print(f"  SP1 delta={sp1_A:+.4f}  passed={e4b_A.get('passed')}  sp_wins={e4b_A.get('sp_wins')}/3")

    # -----------------------------------------------------------------------
    # Scenario B (250h -- re-run NZDCAD with 217h gap unmasked)
    # -----------------------------------------------------------------------
    print(f"\n--- Scenario B: 250h (217h NZDCAD gap unmasked) ---")
    nzdcad_B_oos, nzdcad_B_vf = run_nzdcad_at_threshold(250.0)
    if nzdcad_B_oos is not None:
        all_data_B = [d for d in all_data_A if d["ticker"] != "NZDCAD"] + [nzdcad_B_oos]
        vol_casts_B = dict(vol_casts_A)
        if nzdcad_B_vf is not None:
            vol_casts_B["NZDCAD"] = nzdcad_B_vf
        e4b_B, _ = run_exp4b_silent(all_data_B, vol_casts_B)
        sp1_B = extract_sp1(e4b_B)
        results["B"] = (sp1_B, e4b_B.get("passed"), e4b_B.get("sp_wins"))
        print(f"  SP1 delta={sp1_B:+.4f}  passed={e4b_B.get('passed')}  sp_wins={e4b_B.get('sp_wins')}/3")
    else:
        print("  SKIPPED (run failed)")

    # -----------------------------------------------------------------------
    # Scenario C (500h -- NZDCAD 0 gaps masked, US500 still masked)
    # Uses 6b97d016 NZDCAD (pre-masking) + c03736ca US500 + c03736ca others
    # -----------------------------------------------------------------------
    print(f"\n--- Scenario C: 500h (all NZDCAD gaps unmasked, US500 still masked) ---")
    all_data_C, vol_casts_C = _build_dataset(HASH_UNMASKED, HASH_MASKED)
    if all_data_C:
        e4b_C, _ = run_exp4b_silent(all_data_C, vol_casts_C)
        sp1_C = extract_sp1(e4b_C)
        results["C"] = (sp1_C, e4b_C.get("passed"), e4b_C.get("sp_wins"))
        print(f"  SP1 delta={sp1_C:+.4f}  passed={e4b_C.get('passed')}  sp_wins={e4b_C.get('sp_wins')}/3")
    else:
        print("  SKIPPED (cache missing)")

    # -----------------------------------------------------------------------
    # Scenario D (1400h control -- nothing masked)
    # Uses 6b97d016 for both NZDCAD and US500; other 13 tickers: c03736ca
    # (identical since they have no gaps > any threshold)
    # Expected: SP1 delta ~ +0.145 (pre-masking baseline)
    # -----------------------------------------------------------------------
    print(f"\n--- Scenario D: 1400h control (nothing masked -- pre-masking baseline) ---")
    all_data_D, vol_casts_D = _build_dataset(HASH_UNMASKED, HASH_UNMASKED)
    if all_data_D:
        e4b_D, _ = run_exp4b_silent(all_data_D, vol_casts_D)
        sp1_D = extract_sp1(e4b_D)
        results["D"] = (sp1_D, e4b_D.get("passed"), e4b_D.get("sp_wins"))
        print(f"  SP1 delta={sp1_D:+.4f}  passed={e4b_D.get('passed')}  sp_wins={e4b_D.get('sp_wins')}/3")
    else:
        print("  SKIPPED (cache missing)")

    # -----------------------------------------------------------------------
    # Summary table
    # -----------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("Summary -- SP1 delta at all thresholds")
    print("=" * 70)
    scenario_rows = [
        (150,  200, "A"),
        (200,  200, "A"),
        (250,  150, "B"),
        (300,  150, "B"),
        (500,   50, "C"),
        (1000,  50, "C"),
        (1400,   0, "D"),
    ]
    print(f"  {'Threshold':>10}  {'Bars':>6}  {'SP1 delta':>12}  {'Gate':>6}  {'Verdict':>8}")
    for thr, nbars, sc in scenario_rows:
        if sc not in results:
            print(f"  {thr:>10}h  {nbars:>6}  {'SKIPPED':>12}  {'':>6}  {'':>8}")
            continue
        sp1, passed, sp_wins = results[sc]
        verdict = "PASS" if passed else "FAIL"
        tag = f"[{sc}]"
        print(f"  {thr:>10}h  {nbars:>6}  {sp1:>+12.4f}  {es.GATE_E4B_DELTA:>6}  {verdict:>8}  {tag}")

    # Fragility statement
    if "A" in results and "D" in results:
        sp1_a = results["A"][0]
        sp1_d = results["D"][0]
        if np.isfinite(sp1_a) and np.isfinite(sp1_d):
            move = sp1_a - sp1_d
            gate = es.GATE_E4B_DELTA
            pct = abs(move) / gate * 100
            print(f"\nFragility: removing {200} bars shifted SP1 by {move:+.4f} "
                  f"({pct:.1f}% of gate). Pre-masking +{sp1_d:.4f} -> post-masking +{sp1_a:.4f}.")


if __name__ == "__main__":
    main()
