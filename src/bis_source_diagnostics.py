"""
BIS REER source diagnostics for Study 11.

Checks BIS Broad Real Effective Exchange Rate availability for all 9
non-USD G10 currencies (EUR GBP AUD NZD JPY CHF CAD NOK SEK).

Reports:
  - First and last available observation date per currency
  - Gap count in the monthly series (any missing month)
  - Whether the series is current (< MAX_REER_STALENESS_MONTHS old)
  - Earliest aligned start date across all currencies (effective start of value signal)

Usage:
    python -m src.bis_source_diagnostics
    python -m src.bis_source_diagnostics --no_cache
"""

from __future__ import annotations

import os
import sys
import argparse
from datetime import date

import numpy as np
import pandas as pd

# Add src to path if run as script
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fx_value import (
    BIS_CURRENCIES,
    REER_DIR,
    REER_ROLLING_MONTHS,
    REER_LAG_MONTHS,
    MAX_REER_STALENESS_MONTHS,
    _fetch_reer,
)


def diagnose_reer(cache_dir: str = REER_DIR, no_cache: bool = False) -> None:
    if no_cache and os.path.isdir(cache_dir):
        import shutil
        shutil.rmtree(cache_dir)
        print(f"Cache cleared: {cache_dir}\n")

    today = date.today()
    print(f"BIS REER availability diagnostic  ({today})")
    print(f"{'Currency':<10} {'First':<12} {'Last':<12} {'N months':<10} "
          f"{'Gaps':<8} {'Stale?':<8}")
    print("-" * 65)

    series_list = []
    for ccy in BIS_CURRENCIES:
        try:
            s = _fetch_reer(ccy, cache_dir=cache_dir)
            s = s.dropna()
            first = s.index.min().date()
            last  = s.index.max().date()
            n     = len(s)
            # Monthly gap = expected months between first and last minus actual count
            expected = (
                (last.year - first.year) * 12 + (last.month - first.month) + 1
            )
            gaps = expected - n
            months_old = (today.year - last.year) * 12 + (today.month - last.month)
            stale = months_old > MAX_REER_STALENESS_MONTHS
            print(f"{ccy:<10} {str(first):<12} {str(last):<12} {n:<10} "
                  f"{gaps:<8} {'YES' if stale else 'no':<8}")
            series_list.append(s.rename(ccy))
        except Exception as exc:
            print(f"{ccy:<10} ERROR: {exc}")

    if not series_list:
        print("\nNo series fetched — check BIS URL or network.")
        return

    df = pd.concat(series_list, axis=1)
    # Effective start: first row with all currencies present + rolling window burn-in
    all_present = df.dropna(how="any")
    if all_present.empty:
        print("\nWARNING: no row has all currencies present simultaneously.")
    else:
        burn_in_end = all_present.index[REER_ROLLING_MONTHS - 1] if len(all_present) >= REER_ROLLING_MONTHS else None
        effective_start = (all_present.index[REER_ROLLING_MONTHS - 1 + REER_LAG_MONTHS]
                           if len(all_present) >= REER_ROLLING_MONTHS + REER_LAG_MONTHS
                           else None)
        print(f"\nAll-currency aligned rows: {len(all_present)}")
        print(f"  First aligned month: {all_present.index.min().date()}")
        print(f"  Rolling window burn-in ({REER_ROLLING_MONTHS}m) completes: "
              f"{burn_in_end.date() if burn_in_end is not None else 'N/A'}")
        print(f"  Effective signal start (after lag={REER_LAG_MONTHS}m): "
              f"{effective_start.date() if effective_start is not None else 'N/A'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="BIS REER source diagnostics")
    parser.add_argument("--no_cache", action="store_true",
                        help="Delete cached REER files and re-fetch")
    args = parser.parse_args()
    diagnose_reer(no_cache=args.no_cache)


if __name__ == "__main__":
    main()
