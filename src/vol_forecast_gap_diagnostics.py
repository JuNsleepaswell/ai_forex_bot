"""
Gap inventory and contamination extent for the vol_forecast universe.

vol_forecast.py has a max rolling window of 528 bars (HAR_m = 22-day monthly
component). A gap > 0h causes rolling(528).mean() to carry pre-gap prices into
the 528 bars following the gap. This script measures the scale of that
contamination across all 14 vol_forecast instruments.

Usage:
    cd D:\\ai_forex_bot
    python src/vol_forecast_gap_diagnostics.py
    python src/vol_forecast_gap_diagnostics.py --min_gap_h 50 --max_lookback 528

Output:
    - Per-ticker gap table (size, position, sub-period, OOS contaminated bars)
    - Fleet summary table
    - Saves results/vol_forecast_gap_diagnostics.txt

Compare with execution_study's max_lookback=50. If vol_forecast contamination
is material, a re-run with masking will change the headline study-level pass.
Same correction class as execution_study gap masking (Correction 3, 2026-08-19).
"""

import argparse
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(REPO, "data")
OUT_DIR  = os.path.join(REPO, "results")

# vol_forecast.py constants (must match)
TRAIN_HOURS   = 12 * 30 * 24   # 8640 bars per training window
TEST_HOURS    =  1 * 30 * 24   # 720 bars per test window

# Feature lookback for vol_forecast (max over all rolling windows):
#   HAR_m:         rolling(528).mean()  -- 22-day monthly component
#   VolOfVol_168:  rolling(168).std()
#   HAR_w:         rolling(120).mean()
#   VolOfVol_24:   rolling(24).std()
#   HAR_d:         rolling(24).mean()
FEATURE_LOOKBACK_VOL = {
    "HAR_m":            528,
    "VolOfVol_168":     168,
    "HAR_w":            120,
    "HAR_d":             24,
    "VolOfVol_24":       24,
    "VolRegimeBreadth": 168,  # max of numerator/denominator window
    "RV_lag1":            1,
    "RV_lag4":            4,
    "RV_lag12":          12,
    "RV_lag24":          24,
    "RV_lag168":        168,
}
MAX_LOOKBACK_VOL = max(FEATURE_LOOKBACK_VOL.values())  # 528

# Full vol_forecast universe (execution_study ALL_TICKERS minus US500,
# which is a stock index not run in the 14-instrument FX/gold universe)
VOL_FORECAST_TICKERS = [
    "EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDJPY", "XAUUSD",
    "AUDCAD", "AUDNZD", "EURAUD", "NZDCAD", "EURGBP", "CADCHF", "USDCHF",
]


def _load_h1(ticker: str) -> pd.DataFrame | None:
    path = os.path.join(DATA_DIR, f"{ticker}_SUPER_dataset.csv")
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


def _oos_sub_period(pos_in_oos: int, total_oos: int) -> str:
    """Return SP1/SP2/SP3 label for an OOS position index."""
    sp_size = total_oos / 3
    if pos_in_oos < sp_size:
        return "SP1"
    elif pos_in_oos < 2 * sp_size:
        return "SP2"
    else:
        return "SP3"


def _contaminated_bars(df_len: int, gaps: list, max_lb: int,
                        train_hours: int) -> dict:
    """
    For each gap, count bars within [gap_pos+1, gap_pos+max_lb] that fall
    in the OOS evaluation region (position >= train_hours).

    Returns dict with keys: total_contaminated, oos_contaminated, total_oos
    """
    total_oos = df_len - train_hours
    contaminated = set()
    oos_contaminated = set()

    for pos, _, _ in gaps:
        for b in range(pos + 1, min(pos + max_lb + 1, df_len)):
            contaminated.add(b)
            if b >= train_hours:
                oos_contaminated.add(b)

    return {
        "total_contaminated": len(contaminated),
        "oos_contaminated":   len(oos_contaminated),
        "total_oos":          total_oos,
    }


def main(min_gap_h: float = 100.0, max_lookback: int = MAX_LOOKBACK_VOL):
    print("=" * 72)
    print(f"Vol-forecast gap inventory  (min_gap_h={min_gap_h}h, max_lookback={max_lookback})")
    print(f"Universe: {len(VOL_FORECAST_TICKERS)} instruments")
    print(f"Max rolling window (HAR_m): {MAX_LOOKBACK_VOL} bars")
    print(f"Execution-study max_lookback for comparison: 50 bars")
    print("=" * 72)

    lines = []  # for file output
    lines.append(f"Vol-forecast gap inventory ({min_gap_h}h threshold, max_lookback={max_lookback})")
    lines.append(f"Generated: 2026-08-19")
    lines.append("")

    fleet_gap_rows = []       # (ticker, n_gaps, total_oos_contaminated, pct)
    gap_detail_rows = []      # (ticker, gap_h, position, timestamp, sub_period)

    for ticker in VOL_FORECAST_TICKERS:
        df = _load_h1(ticker)
        if df is None:
            continue

        gaps = _find_gaps(df, min_gap_h)
        contamination = _contaminated_bars(len(df), gaps, max_lookback, TRAIN_HOURS)
        total_oos = contamination["total_oos"]
        oos_cont  = contamination["oos_contaminated"]
        pct = 100.0 * oos_cont / total_oos if total_oos > 0 else 0.0

        fleet_gap_rows.append((ticker, len(gaps), oos_cont, pct, total_oos))

        if gaps:
            print(f"\n  {ticker}  ({len(df)} bars, {total_oos} OOS bars)")
            for pos, ts, h in gaps:
                oos_pos = pos - TRAIN_HOURS
                sp = _oos_sub_period(oos_pos, total_oos) if oos_pos >= 0 else "train"
                print(f"    gap={h:.0f}h  pos={pos:6d}  OOS_pos={oos_pos:6d}  [{sp}]  {ts}")
                gap_detail_rows.append((ticker, h, pos, oos_pos, sp, ts))
        else:
            print(f"\n  {ticker}  ({len(df)} bars, {total_oos} OOS bars)  -- no gaps > {min_gap_h}h")

    # Fleet summary
    print("\n" + "=" * 72)
    print("Fleet contamination summary")
    print(f"{'Ticker':>10}  {'Gaps':>6}  {'OOS bars':>10}  {'Cont. bars':>12}  {'Pct':>8}")
    print("-" * 72)

    lines.append("Fleet contamination summary")
    lines.append(f"{'Ticker':>10}  {'Gaps':>6}  {'OOS bars':>10}  {'Cont. bars':>12}  {'Pct OOS':>8}")

    total_contaminated = 0
    total_oos_all = 0
    for ticker, n_gaps, oos_cont, pct, total_oos in fleet_gap_rows:
        flag = "  *** MATERIAL" if pct >= 0.5 else ""
        print(f"  {ticker:>10}  {n_gaps:>6}  {total_oos:>10}  {oos_cont:>12}  {pct:>7.3f}%{flag}")
        lines.append(f"  {ticker:>10}  {n_gaps:>6}  {total_oos:>10}  {oos_cont:>12}  {pct:>7.3f}%{flag}")
        total_contaminated += oos_cont
        total_oos_all += total_oos

    fleet_pct = 100.0 * total_contaminated / total_oos_all if total_oos_all > 0 else 0.0
    print("-" * 72)
    print(f"  {'FLEET':>10}  {'':>6}  {total_oos_all:>10}  {total_contaminated:>12}  {fleet_pct:>7.3f}%")
    lines.append("-" * 72)
    lines.append(f"  {'FLEET':>10}  {'':>6}  {total_oos_all:>10}  {total_contaminated:>12}  {fleet_pct:>7.3f}%")

    # Gap detail by sub-period
    print("\n" + "=" * 72)
    print("Gap detail — OOS position and sub-period")
    print(f"{'Ticker':>10}  {'Gap (h)':>10}  {'Full_pos':>10}  {'OOS_pos':>10}  {'Sub-per':>10}  Timestamp")

    lines.append("")
    lines.append("Gap detail — OOS position and sub-period")
    for ticker, h, pos, oos_pos, sp, ts in gap_detail_rows:
        row = f"  {ticker:>10}  {h:>10.0f}  {pos:>10}  {oos_pos:>10}  {sp:>10}  {ts}"
        print(row)
        lines.append(row)

    print("\nMax feature lookback by feature:")
    for feat, lb in sorted(FEATURE_LOOKBACK_VOL.items(), key=lambda x: -x[1]):
        print(f"  {feat:<22} = {lb} bars")

    # Save to file
    out_path = os.path.join(OUT_DIR, "vol_forecast_gap_diagnostics.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\nResults written to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min_gap_h", type=float, default=100.0)
    parser.add_argument("--max_lookback", type=int, default=MAX_LOOKBACK_VOL)
    args = parser.parse_args()
    main(args.min_gap_h, args.max_lookback)
