"""
Gap inventory and contamination extent for the pairs_walkforward.py universe.

pairs_walkforward.py reads {ticker}_H1.csv and computes:
  - rolling(ROLL_HEDGE=1000).cov/var  — OLS hedge ratio beta
  - rolling(ROLL_ZSCORE=500).mean/std — spread z-score normalisation

A timestamp gap > 0h causes rolling(1000) statistics to carry pre-gap prices
into the 1000 bars following the gap.  This script measures:
  1. Which instruments have gaps > min_gap_h in the H1 universe
  2. For every pair containing a gapped instrument, contaminated bars

Usage:
    python src/pairs_gap_diagnostics.py
    python src/pairs_gap_diagnostics.py --min_gap_h 65

Output: results/pairs_gap_diagnostics.txt
"""

import argparse
import itertools
import os

import numpy as np
import pandas as pd

REPO     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(REPO, "data")
OUT_DIR  = os.path.join(REPO, "results")

# Must match pairs_walkforward.py constants exactly
MAJORS = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDJPY", "USDCHF", "XAUUSD"]
CROSSES = ["AUDNZD", "AUDCAD", "EURGBP", "EURAUD", "NZDCAD", "CADCHF"]
SCAN_TICKERS = MAJORS + CROSSES  # 14 instruments

ROLL_HEDGE  = 1000
ROLL_ZSCORE = 500
MAX_LOOKBACK = ROLL_HEDGE  # 1000 — the binding window


def _load_h1(ticker: str) -> pd.DataFrame | None:
    path = os.path.join(DATA_DIR, f"{ticker}_H1.csv")
    if not os.path.exists(path):
        print(f"  [MISSING] {path}")
        return None
    df = pd.read_csv(path, index_col="time", parse_dates=True)
    return df


def _find_gaps(df: pd.DataFrame, min_gap_h: float) -> list[tuple[int, str, float]]:
    """Return list of (bar_position, timestamp, gap_hours) for gaps > min_gap_h."""
    dt_h = df.index.to_series().diff().dt.total_seconds() / 3600
    gaps = []
    for i, h in enumerate(dt_h):
        if np.isfinite(h) and h > min_gap_h:
            gaps.append((i, str(df.index[i])[:16], float(h)))
    return gaps


def _find_gaps_in_band(df: pd.DataFrame, lo: float, hi: float) -> list[tuple[int, str, float]]:
    """Return gaps in (lo, hi] hour range."""
    dt_h = df.index.to_series().diff().dt.total_seconds() / 3600
    gaps = []
    for i, h in enumerate(dt_h):
        if np.isfinite(h) and lo < h <= hi:
            gaps.append((i, str(df.index[i])[:16], float(h)))
    return gaps


def _contaminated_count(n_bars: int, gaps: list, max_lb: int) -> int:
    """Count unique bars in [gap_pos+1, gap_pos+max_lb] across all gaps."""
    contaminated = set()
    for pos, _, _ in gaps:
        for b in range(pos + 1, min(pos + max_lb + 1, n_bars)):
            contaminated.add(b)
    return len(contaminated)


def main(min_gap_h: float = 100.0):
    print("=" * 72)
    print(f"Pairs walk-forward gap inventory  (min_gap_h={min_gap_h}h)")
    print(f"Universe: {len(SCAN_TICKERS)} instruments, "
          f"C({len(SCAN_TICKERS)},2) = {len(list(itertools.combinations(SCAN_TICKERS,2)))} pairs")
    print(f"Max rolling window: ROLL_HEDGE={ROLL_HEDGE} bars  ROLL_ZSCORE={ROLL_ZSCORE} bars")
    print("=" * 72)

    lines = []
    lines.append(f"Pairs walk-forward gap inventory (min_gap_h={min_gap_h}h, "
                 f"max_lookback={MAX_LOOKBACK})")
    lines.append("Generated: 2026-08-19")
    lines.append("")

    # ── Step 1: per-instrument gap scan ──────────────────────────────────────
    ticker_gaps = {}     # ticker -> [(pos, ts, h), ...]
    ticker_bars = {}     # ticker -> n_bars
    ticker_band = {}     # ticker -> gaps in 65-100h band

    print("\nPer-instrument scan (gaps > 100h and in 65-100h band):")
    print(f"{'Ticker':>10}  {'Bars':>8}  {'Gaps>100h':>10}  {'Gaps 65-100h':>14}")
    print("-" * 52)
    lines.append("Per-instrument gap scan:")

    gapped_tickers = []
    for tk in SCAN_TICKERS:
        df = _load_h1(tk)
        if df is None:
            continue
        n = len(df)
        gaps_major = _find_gaps(df, min_gap_h)
        gaps_band  = _find_gaps_in_band(df, 65.0, 100.0)
        ticker_gaps[tk] = gaps_major
        ticker_bars[tk] = n
        ticker_band[tk] = gaps_band
        if gaps_major:
            gapped_tickers.append(tk)
        print(f"  {tk:>10}  {n:>8,}  {len(gaps_major):>10}  {len(gaps_band):>14}")
        lines.append(f"  {tk}: {len(gaps_major)} gaps>{min_gap_h}h; "
                     f"{len(gaps_band)} gaps in 65-100h band")

    # ── Step 2: gaps in 65-100h band across full universe ────────────────────
    total_band_gaps = sum(len(v) for v in ticker_band.values())
    print(f"\n65-100h band total across {len(SCAN_TICKERS)} instruments: {total_band_gaps} gaps")
    lines.append(f"\n65-100h band total: {total_band_gaps} gaps across {len(SCAN_TICKERS)} instruments")
    if total_band_gaps > 0:
        print("  Detail:")
        for tk, glist in ticker_band.items():
            for pos, ts, h in glist:
                print(f"    {tk}  {h:.1f}h  pos={pos}  {ts}")
                lines.append(f"    {tk}  {h:.1f}h  pos={pos}  {ts}")
    else:
        print("  (none) — 100h threshold is conservative; no holiday gaps in 65-100h band")
        lines.append("  (none) -- 100h threshold is conservative; no holiday gaps in 65-100h band")

    # ── Step 3: gap detail for gapped instruments ─────────────────────────────
    print(f"\nGap detail (>{min_gap_h}h):")
    lines.append(f"\nGap detail (>{min_gap_h}h):")
    for tk in gapped_tickers:
        for pos, ts, h in ticker_gaps[tk]:
            print(f"  {tk}  {h:.0f}h  pos={pos}  {ts}")
            lines.append(f"  {tk}  {h:.0f}h  pos={pos}  {ts}")

    # ── Step 4: pair-level contamination for pairs containing gapped tickers ──
    all_pairs = list(itertools.combinations(SCAN_TICKERS, 2))
    affected_pairs = [(a, b) for a, b in all_pairs
                      if a in gapped_tickers or b in gapped_tickers]

    print(f"\n{len(affected_pairs)} of {len(all_pairs)} pairs contain a gapped instrument")
    print(f"(ROLL_HEDGE={ROLL_HEDGE}: bars within 1000 of a gap carry stale rolling stats)\n")
    lines.append(f"\n{len(affected_pairs)} of {len(all_pairs)} pairs contain a gapped instrument")
    lines.append(f"ROLL_HEDGE={ROLL_HEDGE}: bars within 1000 of a gap carry stale rolling stats")
    lines.append("")
    lines.append(f"{'Pair':>16}  {'Bars':>8}  {'Cont.':>8}  {'Pct':>7}")
    lines.append("-" * 50)

    print(f"{'Pair':>16}  {'Bars':>8}  {'Cont.bars':>10}  {'Pct':>8}")
    print("-" * 52)

    total_pair_bars = 0
    total_pair_cont = 0

    for tk_a, tk_b in affected_pairs:
        # Pair aligned bar count: inner join length
        # Approximate using shorter of the two (conservative)
        n_a = ticker_bars.get(tk_a, 0)
        n_b = ticker_bars.get(tk_b, 0)
        n_pair = min(n_a, n_b)  # conservative; inner join always <= min

        # Gaps from whichever leg(s) are gapped
        combined_gaps = []
        if tk_a in gapped_tickers:
            combined_gaps.extend(ticker_gaps[tk_a])
        if tk_b in gapped_tickers:
            combined_gaps.extend(ticker_gaps[tk_b])

        cont = _contaminated_count(n_pair, combined_gaps, MAX_LOOKBACK)
        pct  = 100.0 * cont / n_pair if n_pair > 0 else 0.0

        flag = "  ***" if pct >= 1.0 else ""
        pair_label = f"{tk_a}/{tk_b}"
        print(f"  {pair_label:>16}  {n_pair:>8,}  {cont:>10,}  {pct:>7.2f}%{flag}")
        lines.append(f"  {pair_label:>16}  {n_pair:>8,}  {cont:>8,}  {pct:>6.2f}%{flag}")

        total_pair_bars += n_pair
        total_pair_cont += cont

    fleet_pct = 100.0 * total_pair_cont / total_pair_bars if total_pair_bars > 0 else 0.0
    print(f"\n  {'Fleet (affected pairs)':>22}  {total_pair_bars:>8,}  "
          f"{total_pair_cont:>10,}  {fleet_pct:>7.2f}%")
    lines.append(f"\n  Fleet (affected pairs, {len(affected_pairs)} pairs):  "
                 f"{total_pair_bars:,} bars  {total_pair_cont:,} contaminated  {fleet_pct:.2f}%")

    # Save
    out_path = os.path.join(OUT_DIR, "pairs_gap_diagnostics.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\nResults written to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min_gap_h", type=float, default=100.0)
    args = parser.parse_args()
    main(args.min_gap_h)
