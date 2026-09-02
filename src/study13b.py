#!/usr/bin/env python3
"""
study13b.py -- H1 directional signal on low-cost instruments.

Hypothesis: the same signal from Study 2 / execution_study.py, applied to
instruments where Study 13a measured round-trip cost 20-75% below EURUSD,
may clear the break-even that closed it on FX pairs at 1.8 pips.

This is NOT a new edge. It is the existing signal tested where the cost
hurdle is lower. The signal architecture, walk-forward parameters, and
feature set are unchanged.

Pre-committed gates (9 total; pipeline 48 -> 57):
  B2 (per instrument, 3 gates):
    break-even cost <= actual median RT cost (GATE_B2_COST_MULT = 1.0)
  B3 (per instrument x 2 cost levels, 6 gates):
    net Sharpe at median cost >= GATE_B3_SHARPE (0.4) with >= GATE_B3_MIN_TRADES (30)
    net Sharpe at p99 cost   >= GATE_B3_SHARPE_P99 (0.4) with >= GATE_B3_MIN_TRADES (30)

B1 (ATR-normalised edge gate) was dropped 2026-08-27 after an ATR-scaling test
showed the edge does NOT scale with instrument volatility. See FINDINGS.md for
the full analysis. B2 measures the operative question directly.

Usage:
  python src/study13b.py --repro                      # USDJPY reproduction check only (run first)
  python src/study13b.py --ticker USDJPY              # full B2+B3 on one instrument
  python src/study13b.py                              # all three instruments
  python src/study13b.py --fast                       # n_estimators=30, for testing
  python src/study13b.py --ticker USDJPY \\
      --start_date 2024-01-01 --end_date 2026-09-01  # matched-window run
"""

import argparse
import os
import sys
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

from execution_study import (
    _backtest,
    _collect_oos,
    _pip_size,
    _proba_to_sigs,
    _sharpe,
    FORWARD_BARS,
    N_SEEDS,
)

# ---------------------------------------------------------------------------
# Pre-committed constants  (never adjusted after results are seen)
# ---------------------------------------------------------------------------

# Gates
GATE_B2_COST_MULT   = 1.0   # break-even cost <= actual median RT cost
GATE_B3_SHARPE      = 0.4   # net Sharpe at median cost
GATE_B3_SHARPE_P99  = 0.4   # net Sharpe at p99 cost
GATE_B3_MIN_TRADES  = 30    # minimum OOS trades for a valid pass

# Reproduction check -- USDJPY precondition (not a gate)
# Expected range from Study 2's measured 0.192 pips at h=8 on the full data window.
# If USDJPY lands outside [REPRO_H8_LO, REPRO_H8_HI], stop and investigate:
# leakage, wrong gap masking, or data-window error.
REPRO_H8_LO  = 0.10   # pips
REPRO_H8_HI  = 0.35   # pips
REPRO_H8_REF = 0.192  # pips, Study 2 measured

# Leakage tripwire (informational only -- not a gate)
# FX-median (edge/ATR at h=4) across 12 FX pairs from Study 2: 0.037
# If any instrument's ATR-normalised edge exceeds LEAKAGE_TRIPWIRE, flag in output.
STUDY2_FX_ATR_NORM_MEDIAN = 0.037
LEAKAGE_TRIPWIRE_MULT     = 5.0
LEAKAGE_TRIPWIRE          = STUDY2_FX_ATR_NORM_MEDIAN * LEAKAGE_TRIPWIRE_MULT  # 0.185

# Per-instrument cost structure from Study 13a (all values in price points = tick units)
# rt_med_pts  = session-weighted median spread + commission (total round-trip)
# rt_p99_pts  = p99 spread (overall non-rollover) + commission
# atr_active_pts = ATR14 H1 active-session median (London+Overlap+NY 08-19 server local)
# pip_sz for all three instruments: _pip_size(avg_close) == 0.01 (avg_close > 10 for all)
INSTR_COSTS: dict = {
    "USDJPY": {
        "point":           0.001,
        "rt_med_pts":      9.29,    # 1.33 spread + 7.97 comm
        "rt_p99_pts":     21.97,    # 14.00 spread + 7.97 comm
        "atr_active_pts": 224.07,
        "comm_pts":        7.97,
    },
    "NDX100": {
        "point":           0.01,
        "rt_med_pts":    160.00,    # 160.00 spread + 0 comm
        "rt_p99_pts":    300.00,    # 300.00 spread + 0 comm
        "atr_active_pts": 5838.79,
        "comm_pts":        0.0,
    },
    "DJI30": {
        "point":           0.01,
        "rt_med_pts":    100.00,    # 100.00 spread + 0 comm
        "rt_p99_pts":    580.00,    # 580.00 spread + 0 comm
        "atr_active_pts": 7297.50,
        "comm_pts":        0.0,
    },
}

TARGET_TICKERS = ["USDJPY", "NDX100", "DJI30"]

# Per-instrument gap masking threshold (hours) -- passed to _collect_oos gap_min_h.
# Study 2 used GAP_MASK_MIN_H=200h, which targets data outages (e.g. NZDCAD
# 430h+) and deliberately leaves weekend closures (~48-65h) unmasked.
# Weekend closures are scheduled market structure, not data outages; masking
# them would be inconsistent with Study 2's FX treatment and leaves nothing.
# All three instruments use 100h — catches true data outages only.
# NDX100/DJI30 histogram shows zero gaps > 100h in the 2019-2026 sample;
# 0 bars removed is therefore the correct and expected result.
GAP_THRESH: dict = {
    "USDJPY": 100.0,
    "NDX100": 100.0,
    "DJI30":  100.0,
}

HORIZONS = [1, 2, 4, 8, 12, 24]
COST_SWEEP_MULTS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0]
OUT_DIR = os.path.join("results", "study13b")


# ---------------------------------------------------------------------------
# Cost helpers
# ---------------------------------------------------------------------------

def _rt_pips(ticker: str, scenario: str) -> float:
    """Round-trip cost in pips for ticker at scenario ('med' or 'p99').

    For all three target instruments pip_sz = _pip_size(avg_close) = 0.01.
    USDJPY: pip = 0.01, point = 0.001 -> 1 pip = 10 points.
    NDX100/DJI30: pip = 0.01 = point -> 1 pip = 1 point.
    """
    c = INSTR_COSTS[ticker]
    pts = c["rt_med_pts"] if scenario == "med" else c["rt_p99_pts"]
    return pts * c["point"] / 0.01  # pip_sz always 0.01 for these three


def _spread_log_13b(ticker: str, avg_close: float, scenario: str) -> float:
    """Per-side log-return cost for one unit position change.

    Equivalent to execution_study._spread_log but uses per-instrument Study 13a
    costs rather than BASELINE_PIPS_RT / 2.
    """
    rt_pips = _rt_pips(ticker, scenario)
    pip_sz = _pip_size(avg_close)
    return (rt_pips / 2.0) * pip_sz / avg_close


def _assert_cost_13b(spread_log: float, avg_close: float,
                     ticker: str, scenario: str) -> None:
    """Bug #10 equivalent for Study 13b per-instrument costs.

    Verifies spread_log was built from the correct Study 13a cost constant.
    Would fail if: INSTR_COSTS entry is wrong, avg_close is stale, or
    _spread_log_13b was called with the wrong ticker/scenario.
    """
    pip_sz = _pip_size(avg_close)
    implied_per_side = spread_log * avg_close / pip_sz
    expected_per_side = _rt_pips(ticker, scenario) / 2.0
    rel_err = abs(implied_per_side - expected_per_side) / max(expected_per_side, 1e-10)
    assert rel_err < 0.05, (
        f"[{ticker}@{scenario}] cost assertion: implied {implied_per_side:.4f} pips/side, "
        f"expected {expected_per_side:.4f} (rel_err={rel_err:.4f}). "
        f"spread_log={spread_log:.8f}, avg_close={avg_close:.4f}."
    )


# ---------------------------------------------------------------------------
# Signal decay (for reproduction check and leakage tripwire)
# ---------------------------------------------------------------------------

def _compute_decay(ood: dict) -> dict:
    """Median h-bar directional edge in pips per horizon, across N_SEEDS.

    Uses raw sign(p - 0.5) as direction (no threshold filtering), consistent
    with execution_study._exp_signal_decay. This is the diagnostic decay check;
    backtest experiments use _proba_to_sigs for the gated signal.
    """
    probas = ood["probas"]      # (n_oos, N_SEEDS)
    df_pos = ood["oos_df_pos"]  # (n_oos,)
    closes = ood["closes_full"]
    ac     = ood["avg_close"]
    ps     = _pip_size(ac)
    n_oos  = len(df_pos)

    pip_by_h: dict = {h: [] for h in HORIZONS}

    for h in HORIZONS:
        target_pos = df_pos + h
        valid      = target_pos < len(closes)
        lr_h       = np.full(n_oos, np.nan)
        lr_h[valid] = np.log(closes[target_pos[valid]] / (closes[df_pos[valid]] + 1e-12))

        for seed in range(N_SEEDS):
            p_up      = probas[:, seed]
            direction = np.sign(p_up - 0.5)
            ok        = np.isfinite(lr_h)
            if ok.sum() < 30:
                continue
            edge = float(np.nanmean(direction[ok] * lr_h[ok]) * ac / ps)
            pip_by_h[h].append(edge)

    return {h: float(np.nanmedian(vs)) for h, vs in pip_by_h.items() if vs}


# ---------------------------------------------------------------------------
# USDJPY reproduction check (precondition -- stop pipeline on fail)
# ---------------------------------------------------------------------------

def repro_check(ood: dict) -> tuple:
    """Run USDJPY signal decay and verify h=8 edge is in [REPRO_H8_LO, REPRO_H8_HI].

    Returns (passed: bool, edge_h8: float).
    Raises RuntimeError on fail; caller writes partial FINDINGS then exits.
    """
    print("\n" + "=" * 60)
    print("USDJPY REPRODUCTION CHECK (precondition, not a gate)")
    print(f"  Study 2 reference: {REPRO_H8_REF} pips at h=8")
    print(f"  Expected range:    [{REPRO_H8_LO}, {REPRO_H8_HI}] pips")
    print("=" * 60)

    decay = _compute_decay(ood)
    print(f"\n  {'h':>4}  {'edge (pips)':>12}")
    for h in HORIZONS:
        if h in decay:
            flag = "  <-- h=8 check" if h == 8 else ""
            print(f"  {h:>4}h  {decay[h]:>+12.4f}{flag}")

    edge_h8 = decay.get(8, float("nan"))

    if not np.isfinite(edge_h8):
        raise RuntimeError("USDJPY reproduction check: h=8 edge is NaN -- insufficient OOS data")

    if REPRO_H8_LO <= edge_h8 <= REPRO_H8_HI:
        print(f"\n  PASS: h=8 edge {edge_h8:+.4f} pips is within [{REPRO_H8_LO}, {REPRO_H8_HI}]")
        print("  Pipeline reproduces the Study 2 result. Proceed.")
        return True, edge_h8

    raise RuntimeError(
        f"USDJPY reproduction check FAIL: h=8 edge = {edge_h8:+.4f} pips, "
        f"expected [{REPRO_H8_LO}, {REPRO_H8_HI}]. "
        f"Investigate before running indices."
    )


# ---------------------------------------------------------------------------
# Leakage tripwire
# ---------------------------------------------------------------------------

def leakage_check(ticker: str, ood: dict) -> str:
    """Flag if ATR-normalised edge at h=4 exceeds LEAKAGE_TRIPWIRE.

    Informational only -- not a gate.
    """
    decay    = _compute_decay(ood)
    edge_h4  = decay.get(4, float("nan"))
    ac       = ood["avg_close"]
    ps       = _pip_size(ac)
    c        = INSTR_COSTS[ticker]
    atr_pips = c["atr_active_pts"] * c["point"] / ps

    if not np.isfinite(edge_h4) or atr_pips <= 0:
        return "SKIP (insufficient data)"

    norm = edge_h4 / atr_pips
    if norm > LEAKAGE_TRIPWIRE:
        return (
            f"WARNING: edge/ATR = {norm:.4f} at h=4 exceeds tripwire {LEAKAGE_TRIPWIRE:.3f} "
            f"({LEAKAGE_TRIPWIRE_MULT}x FX median). Investigate before treating as a finding."
        )
    return f"OK (edge/ATR = {norm:.4f}, tripwire = {LEAKAGE_TRIPWIRE:.3f})"


# ---------------------------------------------------------------------------
# B2 gate helper (extracted for testability)
# ---------------------------------------------------------------------------

def _b2_gate(sharpe_by_mult: dict) -> tuple:
    """Evaluate B2 break-even gate from per-multiplier Sharpe samples.

    Returns (passed: bool, breakeven_mult: float | None).

    passed requires BOTH:
      1. First crossing (first mult where median Sharpe >= GATE_B3_SHARPE)
         must be <= GATE_B2_COST_MULT (1.0x actual cost).
      2. Strategy must also achieve median Sharpe >= GATE_B3_SHARPE at the
         actual cost level (mult == GATE_B2_COST_MULT).

    Condition 2 prevents the Bug #4/Bug #11 false-pass pattern: a strategy
    that crosses the gate at 0.1x but fails at 1.0x would otherwise pass.

    breakeven_mult is the first crossing regardless of whether the gate passes
    (diagnostic only when gate fails).
    """
    mults = sorted(sharpe_by_mult.keys())
    first_crossing: float | None = None
    sharpe_at_actual: float | None = None

    for m in mults:
        med = float(np.nanmedian(sharpe_by_mult[m]))
        if first_crossing is None and med >= GATE_B3_SHARPE:
            first_crossing = m
        if abs(m - GATE_B2_COST_MULT) < 1e-9:
            sharpe_at_actual = med

    if first_crossing is not None and mults and first_crossing >= max(mults):
        print(
            f"  WARNING: break-even at sweep endpoint ({first_crossing}x). "
            f"Consider extending COST_SWEEP_MULTS."
        )

    if first_crossing is None:
        return False, None  # never reaches gate across entire sweep

    if sharpe_at_actual is None or sharpe_at_actual < GATE_B3_SHARPE:
        # First crossing exists but strategy fails at actual cost (false-pass scenario)
        return False, first_crossing

    if first_crossing > GATE_B2_COST_MULT:
        return False, first_crossing  # first crossing is beyond actual cost

    return True, first_crossing


# ---------------------------------------------------------------------------
# Experiment B2 -- cost sensitivity (break-even check per instrument)
# ---------------------------------------------------------------------------

def exp_b2_cost_sweep(ticker: str, ood: dict, best_h: int = FORWARD_BARS) -> dict:
    """Sweep round-trip cost from 0.1x to 3x actual median cost.

    Gate: _b2_gate -- first crossing <= 1.0x AND strategy passes at actual 1.0x cost.
    Prevents the false-pass pattern where crossing at low cost masks failure at actual cost.

    Signals: _proba_to_sigs (same thresholds as Study 2, min_hold=best_h).
    _backtest called with avg_close=None (Bug #10 assertion disabled);
    _assert_cost_13b verifies the 1x cost is correctly wired before the sweep.
    """
    print(f"\n  [{ticker}] B2 cost sweep (hold={best_h}h)")

    probas = ood["probas"]
    df_pos = ood["oos_df_pos"]
    closes = ood["closes_full"]
    ac     = ood["avg_close"]
    ps     = _pip_size(ac)
    rt_med = _rt_pips(ticker, "med")

    sl_med = _spread_log_13b(ticker, ac, "med")
    _assert_cost_13b(sl_med, ac, ticker, "med")  # pre-flight

    c_arr  = closes[df_pos]  # (n_oos,)
    sharpe_by_mult: dict = {m: [] for m in COST_SWEEP_MULTS}

    for seed in range(N_SEEDS):
        sigs  = _proba_to_sigs(probas[:, seed], min_hold=best_h)
        n     = min(len(c_arr), len(sigs))
        c_n   = c_arr[:n]
        s_n   = sigs[:n]
        c_ext = np.concatenate([c_n, [c_n[-1]]])  # n+1 entries for n bar returns
        for m in COST_SWEEP_MULTS:
            sl = (m * rt_med / 2.0) * ps / ac
            _, net = _backtest(c_ext, s_n, sl, avg_close=None)
            sharpe_by_mult[m].append(_sharpe(net))

    rows = []
    print(f"  {'Cost mult':>10}  {'RT pips':>8}  {'Med Sharpe':>12}  {'IQR':>8}")
    for m in COST_SWEEP_MULTS:
        arr = np.array(sharpe_by_mult[m])
        med = float(np.nanmedian(arr))
        iqr = float(np.nanpercentile(arr, 75) - np.nanpercentile(arr, 25))
        rt  = m * rt_med
        flag = " <- actual" if abs(m - 1.0) < 0.01 else ""
        print(f"  {m:>10.1f}x  {rt:>8.3f}p  {med:>+12.3f}  {iqr:>8.3f}{flag}")
        rows.append({"mult": m, "rt_pips": rt, "med_sharpe": med, "iqr": iqr})

    passed, breakeven_mult = _b2_gate(sharpe_by_mult)

    if breakeven_mult is None:
        be_rt  = None
        be_str = "N/A (no cost level achieves Sharpe >= 0.4)"
    else:
        be_rt  = breakeven_mult * rt_med
        be_str = f"{breakeven_mult:.1f}x actual ({be_rt:.3f} pips)"

    print(f"\n  Break-even: {be_str}")
    print(f"  GATE B2 [{ticker}]: {'PASS' if passed else 'FAIL'}")

    return {
        "passed":             passed,
        "breakeven_mult":     breakeven_mult,
        "breakeven_rt_pips":  be_rt,
        "actual_rt_med_pips": rt_med,
        "rows":               rows,
    }


# ---------------------------------------------------------------------------
# Experiment B3 -- net Sharpe at actual cost (median and p99)
# ---------------------------------------------------------------------------

def exp_b3_net_sharpe(ticker: str, ood: dict, best_h: int = FORWARD_BARS) -> dict:
    """Net Sharpe at Study 13a median and p99 round-trip cost.

    P99 is reported first (the honest bar). A None break-even is never a pass.
    _assert_cost_13b is called before each scenario's backtest loop.
    """
    print(f"\n  [{ticker}] B3 net Sharpe")

    probas = ood["probas"]
    df_pos = ood["oos_df_pos"]
    closes = ood["closes_full"]
    ac     = ood["avg_close"]
    c_arr  = closes[df_pos]  # (n_oos,)

    results: dict = {}
    for scenario in ["p99", "med"]:
        sl = _spread_log_13b(ticker, ac, scenario)
        _assert_cost_13b(sl, ac, ticker, scenario)

        sharpes: list = []
        n_trades: list = []
        for seed in range(N_SEEDS):
            sigs  = _proba_to_sigs(probas[:, seed], min_hold=best_h)
            n     = min(len(c_arr), len(sigs))
            c_n   = c_arr[:n]
            s_n   = sigs[:n]
            c_ext = np.concatenate([c_n, [c_n[-1]]])
            _, net = _backtest(c_ext, s_n, sl, avg_close=None)
            sharpes.append(_sharpe(net))
            n_tr = int(np.sum(np.abs(np.diff(np.concatenate([[0.0], s_n]))) > 0)) // 2
            n_trades.append(n_tr)

        med_sh = float(np.nanmedian(sharpes))
        med_tr = float(np.nanmedian(n_trades))
        rt_pip = _rt_pips(ticker, scenario)
        thr    = GATE_B3_SHARPE_P99 if scenario == "p99" else GATE_B3_SHARPE
        passes = med_sh >= thr and med_tr >= GATE_B3_MIN_TRADES

        print(f"  {scenario.upper()} cost ({rt_pip:.3f} pips RT): "
              f"Sharpe={med_sh:+.3f}  trades={med_tr:.0f}  -> "
              f"{'PASS' if passes else 'FAIL'} (GATE B3_{scenario.upper()} [{ticker}])")
        results[scenario] = {
            "passed":     passes,
            "med_sharpe": med_sh,
            "med_trades": med_tr,
            "rt_pips":    rt_pip,
        }

    return results


# ---------------------------------------------------------------------------
# Plot helpers
# ---------------------------------------------------------------------------

def _plot_cost_sweep(ticker: str, rows: list, actual_rt: float) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    mults = [r["mult"] for r in rows]
    meds  = [r["med_sharpe"] for r in rows]
    ax.plot(mults, meds, "o-", color="steelblue", lw=1.8)
    ax.axhline(GATE_B3_SHARPE, color="red", ls="--", lw=1.0, label=f"Gate = {GATE_B3_SHARPE}")
    ax.axhline(0, color="black", lw=0.5)
    ax.axvline(1.0, color="orange", ls=":", lw=0.9, label="Actual cost (1x)")
    ax.set_xlabel("Cost multiplier (x actual median)")
    ax.set_ylabel("Net Sharpe (median across seeds)")
    ax.set_title(f"{ticker} — B2 cost sweep (actual median = {actual_rt:.3f} pips)")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.2)
    plt.tight_layout()
    out = os.path.join(OUT_DIR, f"{ticker}_b2_sweep.png")
    plt.savefig(out, dpi=100, bbox_inches="tight")
    plt.close()
    print(f"  [plot] {out}")


# ---------------------------------------------------------------------------
# FINDINGS.md auto-generation
# ---------------------------------------------------------------------------

def _write_findings(
    repro_edge_h8: float,
    repro_passed: bool,
    gap_stats: dict,
    b2_results: dict,
    b3_results: dict,
    leakage_status: dict,
    tickers_run: list,
    out_path: str,
    data_window: str = "",
) -> None:
    """gap_stats: {ticker: {"count": int, "total": int, "threshold_h": float}} or str."""
    lines = []
    a = lines.append

    a("# Study 13b — H1 Directional Signal on Low-Cost Instruments")
    a("")
    a(f"**Generated:** {pd.Timestamp.utcnow().strftime('%Y-%m-%d %H:%M UTC')}  ")
    a(f"**Pipeline gates:** 9 (3×B2 + 3×2 B3). Pipeline count: 57 (was 48).")
    if data_window:
        a(f"**Data window:** {data_window}")
    a("")
    a("---")
    a("")
    a("## Framing")
    a("")
    a("This is Study 2's H1 directional signal re-tested on instruments where Study 13a")
    a("measured round-trip cost materially below EURUSD. **No new edge is hypothesised.**")
    a("The signal architecture, walk-forward parameters, and feature set are unchanged.")
    a("")
    a("Study 13a's cost ranking identifies where costs are lower. It does not imply the")
    a("edge is correspondingly larger there. An ATR-scaling test conducted before")
    a("implementation showed the edge is approximately a **fixed pip quantity regardless")
    a("of volatility**. B2 measures the operative question directly.")
    a("")
    a("---")
    a("")
    a("## ATR-Scaling Analysis — Pre-Implementation Finding")
    a("")
    a("Before committing any gate, we tested whether the H1 edge scales with instrument")
    a("volatility using Study 2's 15-pair results.")
    a("")
    a("**Result: The edge does not scale with ATR.**")
    a("")
    a("| Test | Pearson r | p | Spearman r | p |")
    a("|---|---|---|---|---|")
    a("| edge_pips ~ ATR14_pips, h=4 | +0.9696 | <0.001 | +0.2393 | 0.390 |")
    a("| edge_pips ~ ATR14_pips, h=8 | +0.8673 | <0.001 | −0.0893 | 0.752 |")
    a("| (edge/ATR) ~ ATR14_pips, h=4 | −0.4374 | 0.103 | **−0.6393** | **0.010** |")
    a("| (edge/ATR) ~ ATR14_pips, h=8 | −0.2643 | 0.341 | **−0.5500** | **0.034** |")
    a("")
    a("The Pearson +0.97 at h=4 is an outlier artifact: XAUUSD (ATR=382 pips) and US500")
    a("(ATR=870 pips) sit 26× and 60× outside the FX cluster (ATR 9–23 pips). The Spearman")
    a("+0.24 (p=0.39) shows no monotonic relationship. FX-only Pearson: +0.15 (p=0.64).")
    a("The (edge/ATR)~ATR Spearman is significantly **negative** (p=0.010 at h=4): high-ATR")
    a("instruments have proportionally *smaller* normalised edges. ATR normalisation would")
    a("systematically flatter NDX100 and DJI30 for an arithmetic reason unrelated to signal")
    a("quality. The signal gate (B1) was dropped on this basis.")
    a("")
    a("The edge is a fixed pip quantity, not a volatility-proportional one. NDX100 and DJI30")
    a("are not expected to produce larger absolute pip edges than FX pairs. What Study 13a")
    a("found is that their costs are lower in absolute pips. Whether the fixed edge exceeds")
    a("the lower cost is exactly what B2 tests.")
    a("")
    a("**15-pair scatter at h=4** (sorted by ATR):")
    a("")
    a("| Ticker | ATR14 (pips) | edge (pips) | edge/ATR |")
    a("|---|---|---|---|")
    for t, atr, e, n in [
        ("EURGBP",  9.91, +0.4085, 0.0412),
        ("CADCHF", 11.21, +0.6661, 0.0594),
        ("USDCHF", 12.29, +0.4216, 0.0343),
        ("NZDUSD", 12.80, +0.2607, 0.0204),
        ("AUDNZD", 13.06, +0.7471, 0.0572),
        ("AUDUSD", 13.12, +0.3872, 0.0295),
        ("AUDCAD", 13.57, +0.8577, 0.0632),
        ("NZDCAD", 13.79, +0.6604, 0.0479),
        ("EURUSD", 14.56, +0.3210, 0.0220),
        ("USDCAD", 14.69, +0.3605, 0.0245),
        ("USDJPY", 15.36, +0.2986, 0.0194),
        ("GBPUSD", 18.58, +0.1148, 0.0062),
        ("EURAUD", 22.80, +0.8847, 0.0388),
        ("XAUUSD",381.99, +2.3516, 0.0062),
        ("US500", 870.17,+10.5879, 0.0122),
    ]:
        note = " ← outlier (H1_ATR unit confirmed price units, not log-return)" if t in ("XAUUSD", "US500") else ""
        a(f"| {t} | {atr:.2f} | {e:+.4f} | {n:.4f}{note} |")
    a("")
    a(f"FX-only median (edge/ATR, 12 pairs, h=4): {STUDY2_FX_ATR_NORM_MEDIAN:.3f}. "
      f"Leakage tripwire: {LEAKAGE_TRIPWIRE_MULT}× = {LEAKAGE_TRIPWIRE:.3f}.")
    a("")
    a("---")
    a("")
    a("## Cost Inputs from Study 13a")
    a("")
    a("> Costs from demo account, 12 days tick history. Live spreads are typically wider.")
    a("> All net results are upper bounds on live performance.")
    a("")
    a("| Instrument | RT@median (pips) | RT@p99 (pips) | Comm (pips) | ATR_active (pips) |")
    a("|---|---|---|---|---|")
    for tkr in TARGET_TICKERS:
        c  = INSTR_COSTS[tkr]
        pt = c["point"]
        ps = 0.01
        a(f"| {tkr} | {c['rt_med_pts']*pt/ps:.3f} | {c['rt_p99_pts']*pt/ps:.3f} | "
          f"{c['comm_pts']*pt/ps:.3f} | {c['atr_active_pts']*pt/ps:.1f} |")
    a("")
    a("---")
    a("")
    a("## Gap Masking")
    a("")
    a("| Instrument | Threshold (h) | Bars removed | % of dataset |")
    a("|---|---|---|---|")
    for tkr in TARGET_TICKERS:
        thr  = GAP_THRESH.get(tkr, "—")
        info = gap_stats.get(tkr)
        if isinstance(info, dict):
            cnt   = info["count"]
            total = info["total"]
            pct   = 100.0 * cnt / total if total > 0 else 0.0
            a(f"| {tkr} | {thr} | {cnt:,} | {pct:.1f}% |")
        else:
            a(f"| {tkr} | {thr} | {info or 'not run'} | — |")
    a("")
    a("All three instruments use 100h threshold, consistent with Study 2's treatment of FX pairs.")
    a("This targets data outages only (e.g. broker feed failures). Weekend closures (~48–65h)")
    a("are scheduled market structure; Study 2 left FX weekend gaps unmasked on the same logic.")
    a("NDX100/DJI30 histogram shows 0 gaps > 100h in the 2019–2026 sample — 0 bars removed")
    a("is correct. The guard fires only if gaps above threshold are detected but not masked.")
    a("")
    a("---")
    a("")
    a("## USDJPY Reproduction Check (Precondition)")
    a("")
    a(f"Expected h=8 edge: [{REPRO_H8_LO}, {REPRO_H8_HI}] pips (Study 2 ref: {REPRO_H8_REF} pips)")
    if np.isfinite(repro_edge_h8):
        a(f"Observed h=8 edge: {repro_edge_h8:+.4f} pips")
    else:
        a("Observed h=8 edge: N/A")
    a(f"Result: **{'PASS' if repro_passed else 'FAIL — pipeline halted here'}**")
    a("")
    a("---")
    a("")

    if tickers_run:
        a("## Leakage Tripwire")
        a("")
        for tkr in tickers_run:
            a(f"- **{tkr}**: {leakage_status.get(tkr, 'not run')}")
        a("")
        a("---")
        a("")
        a("## Experiment B2 — Cost Sensitivity (Break-even per Instrument)")
        a("")
        a(f"Gate: break-even cost <= actual median RT cost (GATE_B2_COST_MULT = {GATE_B2_COST_MULT}x)")
        a("AND strategy achieves net Sharpe >= gate at actual 1.0x cost (prevents false-pass pattern).")
        a("")
        a("| Instrument | Actual RT@med (pips) | Break-even (pips) | Break-even mult | Gate B2 |")
        a("|---|---|---|---|---|")
        for tkr in tickers_run:
            r  = b2_results.get(tkr, {})
            be = r.get("breakeven_rt_pips")
            bm = r.get("breakeven_mult")
            am = r.get("actual_rt_med_pips", float("nan"))
            p  = r.get("passed", False)
            be_str = f"{be:.3f}" if be is not None else "N/A"
            bm_str = f"{bm:.1f}x" if bm is not None else "N/A"
            am_str = f"{am:.3f}" if np.isfinite(am) else "?"
            a(f"| {tkr} | {am_str} | {be_str} | {bm_str} | {'PASS' if p else 'FAIL'} |")
        a("")
        a("---")
        a("")
        a("## Experiment B3 — Net Sharpe at Actual Cost")
        a("")
        a(f"Gates: Sharpe >= {GATE_B3_SHARPE} at median cost, >= {GATE_B3_SHARPE_P99} at p99, "
          f">= {GATE_B3_MIN_TRADES} OOS trades. P99 is reported first.")
        a("")
        a("| Instrument | Scenario | RT (pips) | Net Sharpe | OOS Trades | Gate B3 |")
        a("|---|---|---|---|---|---|")
        for tkr in tickers_run:
            for sc in ["p99", "med"]:
                r  = b3_results.get(tkr, {}).get(sc, {})
                sh = r.get("med_sharpe", float("nan"))
                tr = r.get("med_trades", 0)
                rp = r.get("rt_pips", float("nan"))
                p  = r.get("passed", False)
                sh_str = f"{sh:+.3f}" if np.isfinite(sh) else "N/A"
                a(f"| {tkr} | {sc.upper()} | {rp:.3f} | {sh_str} | {tr:.0f} | "
                  f"{'PASS' if p else 'FAIL'} |")
        a("")
        a("---")
        a("")
        a("## Gate Summary")
        a("")
        a("| Gate | Instrument | Scenario | Result | Margin |")
        a("|---|---|---|---|---|")
        for tkr in tickers_run:
            r2 = b2_results.get(tkr, {})
            p2 = r2.get("passed", False)
            bm = r2.get("breakeven_mult")
            margin2 = f"{(GATE_B2_COST_MULT - bm):.2f}x headroom" if bm is not None else "N/A"
            a(f"| B2 | {tkr} | — | {'PASS' if p2 else 'FAIL'} | {margin2} |")
            for sc in ["p99", "med"]:
                r3  = b3_results.get(tkr, {}).get(sc, {})
                p3  = r3.get("passed", False)
                sh  = r3.get("med_sharpe", float("nan"))
                thr = GATE_B3_SHARPE_P99 if sc == "p99" else GATE_B3_SHARPE
                margin3 = f"{sh - thr:+.3f}" if np.isfinite(sh) else "N/A"
                a(f"| B3_{sc.upper()} | {tkr} | {sc.upper()} | "
                  f"{'PASS' if p3 else 'FAIL'} | {margin3} |")
        a("")
        a("---")
        a("")

    a("## Limitations")
    a("")
    a("1. **Demo-account costs.** All Study 13a cost figures came from a demo account.")
    a("   Live spreads are typically wider, especially at the p99 tail.")
    a("2. **Spread history: 12 days.** Seasonal variation is not captured; p99 figures")
    a("   understate true tail costs.")
    a("3. **Single broker.** Cost structure varies across brokers.")
    a("4. **Data window mismatch.** The reproduction check uses the full Study 2 USDJPY")
    a("   window (2010–2026). Final B2/B3 comparison uses the matched 2019-01-02 –")
    a("   2026-03-03 window shared with NDX100 and DJI30 (7.7 years).")
    a("5. **Index CFD artifact risk.** NDX100 and DJI30 are derived instruments that")
    a("   gap at cash opens. If an index passes while USDJPY fails, investigate the")
    a("   gap structure before treating it as a finding.")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\n[findings] Written -> {out_path}")


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def _run(args: argparse.Namespace) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    n_est = 30 if args.fast else 100

    start_date:    str | None  = args.start_date or None
    end_date:      str | None  = args.end_date   or None
    drop_features: list | None = [f.strip() for f in args.drop_features.split(",") if f.strip()] or None

    # Reproduction check always uses the full USDJPY window (no date filter, no drops).
    print("\n[study13b] Loading USDJPY OOS data for reproduction check (full window)...")
    ood_usdjpy_full = _collect_oos(
        "USDJPY", n_estimators=n_est, use_cache=not args.no_cache, device="cpu",
        gap_min_h=GAP_THRESH["USDJPY"],
    )
    # drop_features is intentionally not passed to the repro check:
    # it must reproduce Study 2 with the full feature set.
    if ood_usdjpy_full is None:
        print("[ERROR] USDJPY OOS data unavailable.")
        sys.exit(1)

    try:
        repro_passed, repro_h8 = repro_check(ood_usdjpy_full)
    except RuntimeError as e:
        repro_h8 = _compute_decay(ood_usdjpy_full).get(8, float("nan"))
        _write_findings(
            repro_edge_h8=repro_h8, repro_passed=False,
            gap_stats={}, b2_results={}, b3_results={},
            leakage_status={}, tickers_run=[],
            out_path=os.path.join(OUT_DIR, "FINDINGS.md"),
        )
        print(f"\n[study13b] Halted: {e}")
        sys.exit(1)

    if args.repro:
        n_gap = ood_usdjpy_full.get("n_gap_bars_removed", "N/A")
        n_tot = len(ood_usdjpy_full["closes_full"])
        _write_findings(
            repro_edge_h8=repro_h8, repro_passed=True,
            gap_stats={"USDJPY": {"count": n_gap, "total": n_tot,
                                  "threshold_h": GAP_THRESH["USDJPY"]}
                       if isinstance(n_gap, int) else {"count": "N/A", "total": n_tot,
                                                       "threshold_h": GAP_THRESH["USDJPY"]}},
            b2_results={}, b3_results={}, leakage_status={}, tickers_run=[],
            out_path=os.path.join(OUT_DIR, "FINDINGS.md"),
        )
        print("\n[study13b] Reproduction check complete. Exiting (--repro mode).")
        return

    tickers = [args.ticker] if args.ticker else TARGET_TICKERS
    gap_stats:   dict = {}
    b2_results:  dict = {}
    b3_results:  dict = {}
    leakage:     dict = {}

    window_label = ""
    if start_date or end_date:
        parts = []
        if start_date:
            parts.append(f"start={start_date}")
        if end_date:
            parts.append(f"end={end_date}")
        window_label = "matched window (" + ", ".join(parts) + ")"

    for tkr in tickers:
        print(f"\n[study13b] === {tkr} ===")
        path = f"data/{tkr}_SUPER_dataset.csv"
        if not os.path.exists(path):
            print(f"  SKIP: {path} not found.")
            continue

        # Load OOS data with per-instrument gap threshold and optional date filter.
        # USDJPY: reload with matched window if start_date/end_date specified;
        # otherwise reuse the full-window cache (avoids redundant retraining).
        if tkr == "USDJPY" and not start_date and not end_date and not drop_features:
            ood = ood_usdjpy_full
        else:
            ood = _collect_oos(
                tkr, n_estimators=n_est, use_cache=not args.no_cache, device="cpu",
                gap_min_h=GAP_THRESH[tkr],
                start_date=start_date, end_date=end_date,
                drop_features=drop_features,
            )

        if ood is None:
            print(f"  SKIP: {tkr} OOS collection failed.")
            continue

        n_removed = ood.get("n_gap_bars_removed", None)
        n_detected = ood.get("n_gaps_detected", None)
        n_total   = len(ood["closes_full"])
        gap_stats[tkr] = {
            "count":       n_removed if n_removed is not None else "unknown",
            "total":       n_total,
            "threshold_h": GAP_THRESH[tkr],
        }

        # Guard: abort only if gaps above threshold were detected but none masked.
        # Zero bars removed is expected for NDX100/DJI30 at 100h threshold
        # (no data outages in sample). The guard catches masking logic failures,
        # not the normal case of no large gaps.
        if (tkr in ("NDX100", "DJI30")
                and n_detected is not None and n_detected > 0
                and n_removed == 0):
            print(
                f"\n[ABORT] {tkr}: {n_detected} gaps detected above "
                f"{GAP_THRESH[tkr]}h but 0 bars removed.\n"
                f"  Gap masking logic may be broken. Fix before re-running."
            )
            _write_findings(
                repro_edge_h8=repro_h8, repro_passed=True,
                gap_stats=gap_stats, b2_results=b2_results, b3_results=b3_results,
                leakage_status=leakage, tickers_run=list(b2_results.keys()),
                out_path=os.path.join(OUT_DIR, "FINDINGS.md"),
                data_window=window_label,
            )
            sys.exit(1)

        pct = 100.0 * n_removed / n_total if (n_removed and n_total) else 0.0
        print(f"  Gap masking: {GAP_THRESH[tkr]}h threshold, "
              f"{n_removed:,} bars removed ({pct:.1f}% of {n_total:,})")

        leakage[tkr] = leakage_check(tkr, ood)
        print(f"  Leakage tripwire: {leakage[tkr]}")

        b2_results[tkr] = exp_b2_cost_sweep(tkr, ood)
        _plot_cost_sweep(tkr, b2_results[tkr]["rows"], b2_results[tkr]["actual_rt_med_pips"])
        b3_results[tkr] = exp_b3_net_sharpe(tkr, ood)

    _write_findings(
        repro_edge_h8=repro_h8, repro_passed=True,
        gap_stats=gap_stats,
        b2_results=b2_results, b3_results=b3_results,
        leakage_status=leakage, tickers_run=tickers,
        out_path=os.path.join(OUT_DIR, "FINDINGS.md"),
        data_window=window_label,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repro",      action="store_true", help="Run USDJPY reproduction check only")
    parser.add_argument("--ticker",     default="",          help="Run one instrument (USDJPY|NDX100|DJI30)")
    parser.add_argument("--fast",       action="store_true", help="n_estimators=30 for testing")
    parser.add_argument("--no_cache",   action="store_true", help="Ignore existing OOS cache")
    parser.add_argument("--start_date",    default="",  help="ISO date to start data window (e.g. 2024-01-01)")
    parser.add_argument("--end_date",      default="",  help="ISO date to end data window (e.g. 2026-09-01)")
    parser.add_argument("--drop_features", default="",  help="Comma-separated feature names to exclude (e.g. Vol_Regime,ATR_Relative)")
    args = parser.parse_args()
    _run(args)
